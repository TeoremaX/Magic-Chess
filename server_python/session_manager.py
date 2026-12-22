"""Authoritative chess session and transactional physical execution.

Local human moves are reconstructed from final occupied squares on explicit
confirmation. Incoming remote/engine moves are committed only after motors
report completion AND a final sensor snapshot matches the expected position.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from threading import RLock
from uuid import uuid4
import chess
from server_python.config import derive_settings_from_a1
from server_python.occupancy import occupied_squares, classify
from server_python.chess_logic import resolve_occupancy, encode_move, decode_move
from server_python.path_planner import (
    plan_actions,
    PathUnavailable,
    GRAVEYARD_TOTAL_SLOTS,
    LEGACY_GRAVEYARD_SLOT_COUNT,
    LEGACY_MANUAL_RESERVE_SLOT_IDS,
    INITIAL_RESERVE_COLORS,
    INITIAL_RESERVE_PIECE_TYPES,
    graveyard_slot_xy,
    logical_to_bed_mm,
    logical_to_bed_z_mm,
)

PROMOTION_PIECE_TYPES = ("queen", "rook", "bishop", "knight")


def _initial_graveyard_inventory() -> dict[int, dict]:
    return {
        slot: {
            "piece_type": piece_type,
            "color": INITIAL_RESERVE_COLORS[slot],
            "source": "initial_reserve",
            "status": "available",
        }
        for slot, piece_type in INITIAL_RESERVE_PIECE_TYPES.items()
    }


class SessionError(RuntimeError):
    pass


class GameSession:
    def __init__(self, settings, *, motor_publish=None, on_human_move=None, position_reader=None):
        self.settings = settings
        self.lock = RLock()
        self.board = chess.Board()
        self.history: list[str] = []
        self.sensors: set[str] | None = None
        self.sensor_sequence = -1
        self.boot_id = None
        self.pending: dict | None = None
        self.reset_pending_id: str | None = None
        self.reset_scope: str | None = None
        self.graveyard_restore_pending: dict | None = None
        self.reset_state = "idle"
        self.error = ""
        self.capture_slot = 0
        self.graveyard_inventory = _initial_graveyard_inventory()
        self.graveyard_untracked_slots: set[int] = set()
        self.promotion_reserve_used_slots: set[int] = set()
        self.promotion_reserve_uncertain_slots: set[int] = set()
        self.promotion_reserve_in_transit_slots: set[int] = set()
        self.homing_id: str | None = None
        self.homing_state = "not_started"
        self.a1_anchor: dict | None = None
        self.anchor_pending_id: str | None = None
        self.position_reader = position_reader
        self.motor_publish = motor_publish or (lambda msg: None)
        self.on_human_move = on_human_move or (lambda uci, event: None)
        self.mode = settings.mode
        self.board_color = settings.board_color
        self._load()

    def _load(self):
        path = Path(self.settings.storage_file)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        saved_reset_state = data.get("board_reset_state", "idle")
        if saved_reset_state in {"idle", "executing", "completed", "failed", "needs_inspection"}:
            self.reset_state = saved_reset_state
        self.graveyard_inventory = {}
        if data.get("board_id", self.settings.board_id) != self.settings.board_id:
            raise SessionError("Saved board ID does not match the configured board")
        if data.get("game_id", self.settings.game_id) != self.settings.game_id:
            raise SessionError("Saved game ID does not match the configured game")
        board_color = data.get("board_color", self.board_color)
        if board_color not in ("white", "black"):
            raise SessionError("Saved board color must be 'white' or 'black'")
        self.board_color = board_color
        board = chess.Board()
        for move in data.get("moves", []):
            board.push_uci(move)  # Throws if tampered/invalid; never reset silently.
        self.board, self.history = board, list(data.get("moves", []))
        inventory_schema = data.get("inventory_schema", 1)
        if type(inventory_schema) is not int or inventory_schema not in {1, 2, 3, 4}:
            raise SessionError("Saved inventory schema is unsupported")
        legacy_reserve_slots = {
            old_slot: new_slot
            for old_slot, new_slot in zip(range(16, 24), range(28, 36))
        }
        self.capture_slot = data.get("capture_slot", 0)
        max_saved_capture_slot = {
            1: 20,
            2: 16,
            3: 24,
            4: LEGACY_GRAVEYARD_SLOT_COUNT,
        }[
            inventory_schema
        ]
        if type(self.capture_slot) is not int or not 0 <= self.capture_slot <= max_saved_capture_slot:
            raise SessionError("Saved graveyard capture slot is invalid")
        raw_inventory = data.get("graveyard_inventory", {})
        if not isinstance(raw_inventory, dict):
            raise SessionError("Saved graveyard inventory is invalid")
        if inventory_schema < 4:
            migrated_inventory = {}
            for raw_slot, item in raw_inventory.items():
                try:
                    slot = int(raw_slot)
                except (TypeError, ValueError):
                    migrated_inventory[raw_slot] = item
                    continue
                if (str(slot) == raw_slot and slot in legacy_reserve_slots
                        and isinstance(item, dict)
                        and item.get("source") in {"initial_reserve", "promotion_pawn"}):
                    raw_slot = str(legacy_reserve_slots[slot])
                if raw_slot in migrated_inventory:
                    raise SessionError("Saved graveyard inventory has duplicate migrated slots")
                migrated_inventory[raw_slot] = item
            raw_inventory = migrated_inventory
        valid_piece_types = {"pawn", "knight", "bishop", "rook", "queen", "king"}
        valid_inventory_statuses = {"available", "in_transit", "placed", "needs_inspection"}
        for raw_slot, item in raw_inventory.items():
            try:
                slot = int(raw_slot)
            except (TypeError, ValueError) as exc:
                raise SessionError("Saved graveyard slot is invalid") from exc
            if (str(slot) != raw_slot or not 0 <= slot < LEGACY_GRAVEYARD_SLOT_COUNT
                    or not isinstance(item, dict)
                    or item.get("piece_type") not in valid_piece_types
                    or item.get("color") not in {"white", "black"}
                    or item.get("status") not in valid_inventory_statuses):
                raise SessionError("Saved graveyard inventory entry is invalid")
            entry = dict(item)
            if inventory_schema == 2:
                entry["source"] = "capture"
            if entry.get("source") not in {"initial_reserve", "capture", "promotion_pawn"}:
                raise SessionError("Saved graveyard inventory source is invalid")
            source_square = entry.get("source_square")
            if source_square is not None and source_square not in chess.SQUARE_NAMES:
                raise SessionError("Saved graveyard source square is invalid")
            move_uci = entry.get("move_uci")
            if move_uci is not None:
                if not isinstance(move_uci, str):
                    raise SessionError("Saved graveyard move is invalid")
                try:
                    chess.Move.from_uci(move_uci)
                except ValueError as exc:
                    raise SessionError("Saved graveyard move is invalid") from exc
            replacement = entry.get("pending_replacement")
            if replacement is not None:
                if (not isinstance(replacement, dict)
                        or replacement.get("piece_type") not in valid_piece_types
                        or replacement.get("color") not in {"white", "black"}
                        or replacement.get("source") != "promotion_pawn"
                        or replacement.get("status") != "in_transit"):
                    raise SessionError("Saved pending graveyard replacement is invalid")
            replaced_piece = entry.get("replaced_piece")
            if replaced_piece is not None:
                if (entry.get("source") != "promotion_pawn"
                        or not isinstance(replaced_piece, dict)
                        or replaced_piece.get("source") not in {"initial_reserve", "capture"}
                        or replaced_piece.get("piece_type") not in valid_piece_types
                        or replaced_piece.get("color") not in {"white", "black"}
                        or replaced_piece.get("status") not in {"available", "placed"}):
                    raise SessionError("Saved promotion reserve identity is invalid")
            self.graveyard_inventory[slot] = entry
        raw_untracked_slots = data.get("graveyard_untracked_slots", [])
        if (not isinstance(raw_untracked_slots, list)
                or any(type(slot) is not int or not 0 <= slot < LEGACY_GRAVEYARD_SLOT_COUNT
                       for slot in raw_untracked_slots)):
            raise SessionError("Saved untracked graveyard slots are invalid")
        self.graveyard_untracked_slots = set(raw_untracked_slots)
        used_reserves = data.get("promotion_reserve_used_slots", [])
        uncertain_reserves = data.get("promotion_reserve_uncertain_slots", [])
        in_transit_reserves = data.get("promotion_reserve_in_transit_slots", [])
        for reserve_slots in (used_reserves, uncertain_reserves, in_transit_reserves):
            if (not isinstance(reserve_slots, list)
                    or any(type(slot) is not int or not 0 <= slot < LEGACY_GRAVEYARD_SLOT_COUNT
                           for slot in reserve_slots)):
                raise SessionError("Saved promotion reserve state is invalid")
        if inventory_schema < 4:
            self.graveyard_untracked_slots = {
                legacy_reserve_slots.get(slot, slot)
                for slot in self.graveyard_untracked_slots
            }
            used_reserves = [legacy_reserve_slots.get(slot, slot) for slot in used_reserves]
            uncertain_reserves = [
                legacy_reserve_slots.get(slot, slot) for slot in uncertain_reserves
            ]
            in_transit_reserves = [
                legacy_reserve_slots.get(slot, slot) for slot in in_transit_reserves
            ]
        if self.graveyard_untracked_slots.intersection(self.graveyard_inventory):
            raise SessionError("Saved graveyard inventory overlaps or exceeds the capture counter")
        self.promotion_reserve_used_slots = set(used_reserves)
        self.promotion_reserve_uncertain_slots = set(uncertain_reserves)
        self.promotion_reserve_in_transit_slots = set(in_transit_reserves)
        if inventory_schema < 3:
            legacy_capture_slots = min(
                self.capture_slot,
                20 if inventory_schema == 1 else 16,
            )
            if inventory_schema == 1:
                self.graveyard_untracked_slots.update(
                    range(min(legacy_capture_slots, LEGACY_GRAVEYARD_SLOT_COUNT))
                )
                self.graveyard_untracked_slots.update(INITIAL_RESERVE_PIECE_TYPES)
                self.graveyard_untracked_slots.update(LEGACY_MANUAL_RESERVE_SLOT_IDS)
            self.promotion_reserve_uncertain_slots.update(self.promotion_reserve_used_slots)
            if inventory_schema == 1 and self.capture_slot > 16:
                self.error = (
                    "Legacy graveyard slots overlap promotion reserves; inspect and clear inventory"
                )
        for slot, piece_type in INITIAL_RESERVE_PIECE_TYPES.items():
            if slot in self.graveyard_inventory or slot in self.graveyard_untracked_slots:
                continue
            if (slot in self.promotion_reserve_used_slots
                    or slot in self.promotion_reserve_uncertain_slots
                    or slot in self.promotion_reserve_in_transit_slots):
                self.graveyard_untracked_slots.add(slot)
                continue
            self.graveyard_inventory[slot] = {
                "piece_type": piece_type,
                "color": INITIAL_RESERVE_COLORS[slot],
                "source": "initial_reserve",
                "status": "available",
            }
        self.capture_slot = self._next_free_graveyard_slot()
        stored_mode = data.get("mode", self.mode)
        if stored_mode != self.mode and self.history:
            raise SessionError("Mode differs from a saved active game; restore the previous mode or archive/reset its state")
        if data.get("reset_in_flight"):
            self.error = (
                f"{self.error}; Previous process stopped during a physical board reset; "
                "manual inspection required"
            ).strip("; ")
            self.reset_state = "needs_inspection"
        if data.get("motion_in_flight"):
            for item in self.graveyard_inventory.values():
                if item["status"] == "in_transit":
                    item["status"] = "needs_inspection"
            self.promotion_reserve_uncertain_slots.update(self.promotion_reserve_in_transit_slots)
            self.promotion_reserve_in_transit_slots.clear()
            restart_error = "Previous process stopped during a physical command; manual inspection required"
            self.error = f"{self.error}; {restart_error}" if self.error else restart_error

    def _save(self):
        path = Path(self.settings.storage_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps({"inventory_schema": 4,
                                   "board_id": self.settings.board_id,
                                   "game_id": self.settings.game_id,
                                   "moves": self.history, "capture_slot": self.capture_slot,
                                   "graveyard_inventory": {
                                       str(slot): item for slot, item in sorted(self.graveyard_inventory.items())
                                   },
                                   "graveyard_untracked_slots": sorted(self.graveyard_untracked_slots),
                                   "promotion_reserve_used_slots": sorted(self.promotion_reserve_used_slots),
                                   "promotion_reserve_uncertain_slots": sorted(self.promotion_reserve_uncertain_slots),
                                   "promotion_reserve_in_transit_slots": sorted(self.promotion_reserve_in_transit_slots),
                                   "board_color": self.board_color,
                                   "mode": self.mode,
                                   "motion_in_flight": self.pending is not None,
                                   "reset_in_flight": (
                                       self.reset_pending_id is not None
                                       or self.reset_state in {"failed", "needs_inspection"}
                                   ),
                                   "board_reset_state": self.reset_state}, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def _next_free_graveyard_slot(self) -> int:
        occupied = set(self.graveyard_inventory) | self.graveyard_untracked_slots
        return next(
            (slot for slot in range(GRAVEYARD_TOTAL_SLOTS) if slot not in occupied),
            GRAVEYARD_TOTAL_SLOTS,
        )

    def _graveyard_xy(self, slot: int) -> tuple[float, float]:
        return graveyard_slot_xy(
            slot,
            cell_size_mm=getattr(self.settings, "cell_size_mm", 27.43),
            origin_y_mm=getattr(self.settings, "board_origin_y_mm", 1.571429),
            first_x_mm=getattr(self.settings, "graveyard_first_x_mm", 7.7),
            step_x_mm=getattr(self.settings, "graveyard_step_x_mm", 18.0),
            columns=getattr(self.settings, "graveyard_columns", 12),
            rows=getattr(self.settings, "graveyard_rows", 3),
            side=getattr(self.settings, "graveyard_side", "back"),
            board_border_y_mm=getattr(self.settings, "board_border_y_mm", 0.0),
            gap_y_mm=getattr(self.settings, "graveyard_gap_y_mm", 24.571429),
            step_y_mm=getattr(self.settings, "graveyard_step_y_mm", 25.0),
            piece_radius_mm=getattr(self.settings, "graveyard_piece_radius_mm", 7.7),
            x_min_mm=getattr(self.settings, "motion_x_min_mm", 0.0),
            x_max_mm=getattr(self.settings, "motion_x_max_mm", 218.0),
            y_min_mm=getattr(self.settings, "motion_y_min_mm", 0.0),
            y_max_mm=getattr(self.settings, "motion_y_max_mm", 300.0),
            cell_size_y_mm=getattr(
                self.settings, "effective_cell_size_y_mm",
                getattr(self.settings, "cell_size_mm", 26.857143),
            ),
            row_y_mm=(
                getattr(self.settings, "graveyard_row1_y_mm", 241.0),
                getattr(self.settings, "graveyard_row2_y_mm", 272.0),
                getattr(self.settings, "graveyard_row3_y_mm", 297.0),
            ),
        )

    def set_board_color(self, color: str) -> None:
        if color not in ("white", "black"):
            raise ValueError("board_color must be 'white' or 'black'")
        with self.lock:
            self.board_color = color
            self._save()

    def status(self) -> dict:
        with self.lock:
            observed = self.sensors
            reserve_inventory = []
            manual_reserve_inventory = []
            manual_untracked_inventory = []
            physical_inventory = {
                slot: item for slot, item in self.graveyard_inventory.items()
                if slot < GRAVEYARD_TOTAL_SLOTS
            }
            physical_untracked_slots = {
                slot for slot in self.graveyard_untracked_slots
                if slot < GRAVEYARD_TOTAL_SLOTS
            }
            cell_size_x = getattr(
                self.settings, "effective_cell_size_x_mm",
                getattr(self.settings, "cell_size_mm", 27.428571),
            )
            cell_size_y = getattr(
                self.settings, "effective_cell_size_y_mm",
                getattr(self.settings, "cell_size_mm", 26.857143),
            )
            origin_x = getattr(self.settings, "board_origin_x_mm", -6.014286)
            origin_y = getattr(self.settings, "board_origin_y_mm", 1.571429)
            board_width_x = 8 * cell_size_x
            board_width_y = 8 * cell_size_y
            grab_height = getattr(
                self.settings,
                "effective_z_grab_height",
                getattr(self.settings, "z_grab_height", 15.0),
            )
            for slot, item in sorted(self.graveyard_inventory.items()):
                if slot >= GRAVEYARD_TOTAL_SLOTS:
                    manual_reserve_inventory.append({
                        "legacy_slot": slot,
                        **item,
                        "location": "manual",
                    })
                    continue
                if item["piece_type"] not in PROMOTION_PIECE_TYPES:
                    continue
                x_mm, y_mm = self._graveyard_xy(slot)
                reserve_inventory.append({
                    "slot": slot,
                    **item,
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                })
            captured_inventory = []
            untracked_inventory = []
            for slot in sorted(self.graveyard_untracked_slots):
                if slot >= GRAVEYARD_TOTAL_SLOTS:
                    manual_untracked_inventory.append({
                        "legacy_slot": slot,
                        "piece_type": "unknown",
                        "color": "unknown",
                        "status": "identity_unknown",
                        "location": "manual",
                    })
                    continue
                x_mm, y_mm = self._graveyard_xy(slot)
                untracked_inventory.append({
                    "slot": slot,
                    "piece_type": "unknown",
                    "color": "unknown",
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                    "status": "identity_unknown",
                })
            for slot, item in sorted(self.graveyard_inventory.items()):
                if slot >= GRAVEYARD_TOTAL_SLOTS:
                    continue
                x_mm, y_mm = self._graveyard_xy(slot)
                captured_inventory.append({"slot": slot, **item, "x_mm": x_mm, "y_mm": y_mm})
            return {
                "calibration_geometry": {
                    "cell_size_mm": getattr(self.settings, "cell_size_mm", 27.43),
                    "cell_size_x_mm": cell_size_x,
                    "cell_size_y_mm": cell_size_y,
                    "board_playable_bounds_mm": {
                        "x_min": origin_x,
                        "x_max": origin_x + board_width_x,
                        "y_min": origin_y,
                        "y_max": origin_y + board_width_y,
                    },
                    "board_outer_bounds_mm": {
                        "x_min": origin_x - getattr(self.settings, "board_border_x_mm", 0.0),
                        "x_max": origin_x + board_width_x + getattr(self.settings, "board_border_x_mm", 0.0),
                        "y_min": origin_y - getattr(self.settings, "board_border_y_mm", 0.0),
                        "y_max": origin_y + board_width_y + getattr(self.settings, "board_border_y_mm", 0.0),
                    },
                    "safe_motion_bounds_mm": {
                        "x_min": getattr(self.settings, "motion_x_min_mm", 0.0),
                        "x_max": getattr(self.settings, "motion_x_max_mm", 218.0),
                        "y_min": getattr(self.settings, "motion_y_min_mm", 0.0),
                        "y_max": getattr(self.settings, "motion_y_max_mm", 300.0),
                        "z_min": getattr(self.settings, "motion_z_min_mm", 0.0),
                        "z_max": getattr(self.settings, "motion_z_max_mm", 380.0),
                    },
                    "z_calibration_mm": {
                        "board_surface": getattr(self.settings, "board_surface_z_mm", 0.0),
                        "rank8_delta": getattr(self.settings, "board_z_delta_rank8_mm", -4.0),
                        "graveyard": getattr(self.settings, "graveyard_z_mm", 7.5),
                        "neck_engage_above_board": getattr(
                            self.settings, "neck_engage_height_mm", 24.5
                        ),
                        "effective_grab_height": grab_height,
                        "tool_offset": getattr(self.settings, "tool_offset_z_mm", 0.0),
                        "travel_safe": getattr(self.settings, "z_travel_safe", 55.0),
                        "lift_after_pick": getattr(self.settings, "z_lift_after_pick_mm", 40.0),
                    },
                    "graveyard_first_center_mm": self._graveyard_xy(0),
                    "graveyard_last_center_mm": self._graveyard_xy(GRAVEYARD_TOTAL_SLOTS - 1),
                    "graveyard_side": getattr(self.settings, "graveyard_side", "back"),
                    "fork_approach_mm": getattr(self.settings, "fork_approach_mm", 27.5),
                    "fork_release_retreat_y_mm": getattr(
                        self.settings, "fork_release_retreat_y_mm", 12.0
                    ),
                    "park_x_mm": getattr(self.settings, "park_x_mm", 109.0),
                    "vision_park_y_mm": getattr(self.settings, "vision_park_y_mm", 0.0),
                    "vision_park_z_mm": getattr(self.settings, "vision_park_z_mm", 55.0),
                },
                "a1_anchor": self.a1_anchor,
                "mode": self.mode, "fen": self.board.fen(), "moves": list(self.history),
                "homing": self.homing_state,
                "motion_calibrated": bool(getattr(self.settings, "motion_calibrated", False)),
                "promotion_automation_enabled": bool(
                    getattr(self.settings, "promotion_auto_enabled", False)
                ),
                "turn": "white" if self.board.turn else "black",
                "outcome": str(self.board.outcome(claim_draw=True)) if self.board.is_game_over(claim_draw=True) else None,
                "sensor_connected": observed is not None,
                "observed": sorted(observed) if observed is not None else None,
                "physical_sync": observed == occupied_squares(self.board) if observed is not None and self.pending is None else False,
                "occupancy": classify(self.board, observed) if observed is not None and self.pending is None else None,
                "pending": None if self.pending is None else {
                    "command_id": self.pending.get("command_id"),
                    "manual_promotion_required": bool(self.pending.get("needs_piece_swap")),
                    "state": self.pending["state"],
                    "uci": self.pending["move"].uci(),
                    "remaining": len(self.pending["commands"]) - self.pending["index"]},
                "board_reset": {
                    "state": self.reset_state,
                    "command_id": self.reset_pending_id,
                    "physical_reset_explicit": True,
                },
                "capture_slots_used": sum(
                    1 for item in physical_inventory.values()
                    if item.get("source") != "initial_reserve"
                ) + len(physical_untracked_slots),
                "capture_slots_remaining": GRAVEYARD_TOTAL_SLOTS
                - len(physical_inventory) - len(physical_untracked_slots),
                "graveyard_slots_occupied": len(physical_inventory) + len(physical_untracked_slots),
                "graveyard_slots_free": (
                    GRAVEYARD_TOTAL_SLOTS
                    - len(physical_inventory)
                    - len(physical_untracked_slots)
                ),
                "graveyard_next_free_slot": self._next_free_graveyard_slot(),
                "graveyard_untracked_inventory": untracked_inventory,
                "manual_reserve_inventory": manual_reserve_inventory,
                "manual_untracked_inventory": manual_untracked_inventory,
                "graveyard_coordinates_attested": bool(
                    getattr(self.settings, "motion_calibrated", False)
                ),
                "graveyard_inventory": captured_inventory,
                "promotion_reserves": reserve_inventory,
                "promotion_reserve_remaining": {
                    piece: sum(
                        1 for slot, item in self.graveyard_inventory.items()
                        if slot < GRAVEYARD_TOTAL_SLOTS
                        if item["piece_type"] == piece
                        and item["status"] in {"available", "placed"}
                    )
                    for piece in ("queen", "rook", "knight")
                },
                "promotion_reserve_remaining_by_color": {
                    color: {
                        piece: sum(
                            1 for slot, item in self.graveyard_inventory.items()
                            if slot < GRAVEYARD_TOTAL_SLOTS
                            if item["piece_type"] == piece
                            and item["color"] == color
                            and item["status"] in {"available", "placed"}
                        )
                        for piece in PROMOTION_PIECE_TYPES
                    }
                    for color in ("white", "black")
                },
                "error": self.error,
            }

    def _reset_location_waypoint(self, location: tuple[str, str | int]) -> dict:
        kind, value = location
        if kind == "square":
            square = str(value)
            gx = chess.square_file(chess.parse_square(square))
            gy = chess.square_rank(chess.parse_square(square))
            cell_x = getattr(
                self.settings, "effective_cell_size_x_mm",
                getattr(self.settings, "cell_size_mm", 27.428571),
            )
            cell_y = getattr(
                self.settings, "effective_cell_size_y_mm",
                getattr(self.settings, "cell_size_mm", 26.857143),
            )
            x_mm, y_mm = logical_to_bed_mm(
                gx, gy,
                cell_size_mm=getattr(self.settings, "cell_size_mm", 27.43),
                origin_x_mm=getattr(self.settings, "board_origin_x_mm", -6.014286),
                origin_y_mm=getattr(self.settings, "board_origin_y_mm", 1.571429),
                board_color=self.board_color,
                x_min_mm=getattr(self.settings, "motion_x_min_mm", 0.0),
                x_max_mm=getattr(self.settings, "motion_x_max_mm", 218.0),
                y_min_mm=getattr(self.settings, "motion_y_min_mm", 0.0),
                y_max_mm=getattr(self.settings, "motion_y_max_mm", 300.0),
                cell_size_x_mm=cell_x,
                cell_size_y_mm=cell_y,
            )
            physical_rank = 7 - gy if self.board_color == "black" else gy
            waypoint = {"square": square, "x_mm": x_mm, "y_mm": y_mm}
            row1_z = getattr(self.settings, "effective_z_grab_height", None)
            if (getattr(self.settings, "board_z_delta_rank8_mm", 0.0) != 0.0
                    or getattr(self.settings, "graveyard_z_mm", None) is not None):
                waypoint["z_mm"] = logical_to_bed_z_mm(
                    gy,
                    self.board_color,
                    row1_z,
                    getattr(self.settings, "board_z_delta_rank8_mm", 0.0),
                )
            approach_direction = 1 if physical_rank == 0 else -1
            waypoint["approach_mm"] = getattr(self.settings, "fork_approach_mm", 27.5)
            waypoint["approach_direction_y"] = approach_direction
            waypoint["retreat_mm"] = getattr(
                self.settings, "fork_release_retreat_y_mm", 12.0
            )
            waypoint["retreat_direction_y"] = approach_direction
            return waypoint

        slot = int(value)
        x_mm, y_mm = self._graveyard_xy(slot)
        boardward_direction = -1 if getattr(
            self.settings, "graveyard_side", "back"
        ) == "back" else 1
        waypoint = {"slot": slot, "x_mm": x_mm, "y_mm": y_mm}
        graveyard_z = getattr(self.settings, "graveyard_z_mm", None)
        if graveyard_z is not None:
            waypoint["z_mm"] = graveyard_z
        waypoint["approach_mm"] = getattr(self.settings, "fork_approach_mm", 27.5)
        waypoint["approach_direction_y"] = boardward_direction
        waypoint["retreat_mm"] = getattr(
            self.settings, "fork_release_retreat_y_mm", 12.0
        )
        waypoint["retreat_direction_y"] = boardward_direction
        return waypoint

    def _track_reset_identities(self) -> tuple[dict[str, tuple[str, str | int]], dict[str, tuple[str, str | int]]]:
        """Replay history to map every piece token to its current and initial locations."""
        initial = chess.Board()
        tokens_at = {
            square: f"piece:{square}"
            for square in chess.SQUARE_NAMES
            if initial.piece_at(chess.parse_square(square)) is not None
        }
        locations: dict[str, tuple[str, str | int]] = {
            token: ("square", square) for square, token in tokens_at.items()
        }
        targets = dict(locations)
        for slot in INITIAL_RESERVE_PIECE_TYPES:
            token = f"reserve:{slot}"
            locations[token] = ("slot", slot)
            targets[token] = ("slot", slot)

        captured_entries = {
            slot: item for slot, item in self.graveyard_inventory.items()
            if slot < GRAVEYARD_TOTAL_SLOTS and item.get("source") == "capture"
        }
        promotion_entries: dict[int, dict] = {
            slot: item for slot, item in self.graveyard_inventory.items()
            if slot < GRAVEYARD_TOTAL_SLOTS and item.get("source") == "promotion_pawn"
        }
        for slot, item in promotion_entries.items():
            replaced_piece = item.get("replaced_piece")
            if isinstance(replaced_piece, dict) and replaced_piece.get("source") == "capture":
                captured_entries[slot] = replaced_piece
        claimed_capture_slots: set[int] = set()
        claimed_promotion_slots: set[int] = set()

        for move_uci in self.history:
            move = chess.Move.from_uci(move_uci)
            moving_token = tokens_at.pop(chess.square_name(move.from_square), None)
            if moving_token is None:
                raise SessionError(f"Reset history has no physical piece at {move.from_square}")
            moving_square = chess.square_name(move.from_square)
            if initial.is_capture(move):
                captured_square = move.to_square
                if initial.is_en_passant(move):
                    captured_square += -8 if initial.turn == chess.WHITE else 8
                captured_name = chess.square_name(captured_square)
                captured_piece = initial.piece_at(captured_square)
                captured_token = tokens_at.pop(captured_name, None)
                if captured_token is None or captured_piece is None:
                    raise SessionError("Reset history has an untracked captured piece")
                candidates = [
                    (slot, item) for slot, item in captured_entries.items()
                    if slot not in claimed_capture_slots
                    and item.get("move_uci") == move_uci
                    and item.get("source_square") == captured_name
                    and item.get("piece_type") == chess.piece_name(captured_piece.piece_type)
                    and item.get("color") == chess.COLOR_NAMES[captured_piece.color]
                    and item.get("status") == "placed"
                ]
                if not candidates:
                    raise SessionError(
                        f"Captured piece from {captured_name} has no tracked cemetery slot"
                    )
                slot, _ = min(candidates, key=lambda candidate: candidate[0])
                claimed_capture_slots.add(slot)
                locations[captured_token] = ("slot", slot)

            if move.promotion:
                candidates = [
                    (slot, item) for slot, item in promotion_entries.items()
                    if slot not in claimed_promotion_slots
                    and item.get("move_uci") == move_uci
                    and item.get("source_square") == moving_square
                    and item.get("status") == "placed"
                ]
                if not candidates:
                    raise SessionError(
                        "A promoted piece has no tracked reserve/pawn slot; inspect it manually"
                    )
                slot, _ = min(candidates, key=lambda candidate: candidate[0])
                claimed_promotion_slots.add(slot)
                slot_tokens = [
                    token for token, location in locations.items()
                    if location == ("slot", slot)
                ]
                if len(slot_tokens) != 1:
                    raise SessionError("Promotion used a slot without a known reserve piece")
                reserve_token = slot_tokens[0]
                locations[moving_token] = ("slot", slot)
                promoted_token = reserve_token
                locations[promoted_token] = ("square", chess.square_name(move.to_square))
            else:
                promoted_token = moving_token
                locations[moving_token] = ("square", chess.square_name(move.to_square))
            tokens_at[chess.square_name(move.to_square)] = promoted_token

            if initial.is_castling(move):
                rank = chess.square_rank(move.from_square)
                if chess.square_file(move.to_square) > chess.square_file(move.from_square):
                    rook_from, rook_to = chess.square(7, rank), chess.square(5, rank)
                else:
                    rook_from, rook_to = chess.square(0, rank), chess.square(3, rank)
                rook_token = tokens_at.pop(chess.square_name(rook_from), None)
                if rook_token is None:
                    raise SessionError("Reset history has no rook for castling")
                tokens_at[chess.square_name(rook_to)] = rook_token
                locations[rook_token] = ("square", chess.square_name(rook_to))
            initial.push(move)

        if set(tokens_at) != {
            square for square in chess.SQUARE_NAMES
            if self.board.piece_at(chess.parse_square(square)) is not None
        }:
            raise SessionError("Tracked reset position does not match the chess history")
        if set(captured_entries) != claimed_capture_slots:
            raise SessionError("Cemetery contains captured pieces not explained by game history")
        if set(promotion_entries) != claimed_promotion_slots:
            raise SessionError("Cemetery contains promotion pieces not explained by game history")
        if any(slot < GRAVEYARD_TOTAL_SLOTS for slot in self.graveyard_untracked_slots):
            raise SessionError("Cemetery has unknown occupied slots; inspect them before reset")
        for slot, item in self.graveyard_inventory.items():
            if slot >= GRAVEYARD_TOTAL_SLOTS:
                continue
            if item.get("status") not in {"available", "placed"}:
                raise SessionError("Cemetery has a piece in an uncertain state; inspect before reset")
            if item.get("source") not in {"initial_reserve", "capture", "promotion_pawn"}:
                raise SessionError(f"Cemetery slot {slot} has an unknown piece origin")
            if item.get("source") == "initial_reserve":
                token = f"reserve:{slot}"
                if token not in locations:
                    raise SessionError(f"Initial reserve in slot {slot} is not tracked")
                locations[token] = ("slot", slot)
        return locations, targets

    def _slot_distance_from_board(self, slot: int) -> tuple[float, int]:
        # Smaller is nearer the board, for either front or back cemetery.
        return (self._graveyard_xy(slot)[1], slot) if getattr(
            self.settings, "graveyard_side", "back"
        ) == "back" else (-self._graveyard_xy(slot)[1], slot)

    def _build_board_reset_plan(self) -> list[dict]:
        """Track piece identities through history, then plan collision-free transfers."""
        locations, targets = self._track_reset_identities()

        # A reset is deliberately two-phase.  Never weave through occupied board
        # cells: the static fork must always enter and leave through -Y, so every
        # board piece first goes to a known empty cemetery slot.
        plan: list[dict] = []

        def append_transfer(token: str, destination: tuple[str, str | int], phase: str) -> None:
            origin = locations[token]
            plan.append({
                "type": "transfer",
                "action": "reset",
                "reset_phase": phase,
                "piece": token,
                "waypoints": [
                    self._reset_location_waypoint(origin),
                    self._reset_location_waypoint(destination),
                ],
            })
            locations[token] = destination

        board_tokens = sorted(
            (token for token, location in locations.items() if location[0] == "square"),
            key=lambda token: (chess.square_rank(chess.parse_square(str(locations[token][1]))),
                               chess.square_file(chess.parse_square(str(locations[token][1])))),
        )
        occupied_slots = {int(value) for kind, value in locations.values() if kind == "slot"}
        free_slots = [slot for slot in range(GRAVEYARD_TOTAL_SLOTS) if slot not in occupied_slots]
        if len(free_slots) < len(board_tokens):
            raise SessionError("Cemetery has insufficient free physical slots for a safe reset")
        # Allocate far-to-near while clearing ranks 1->8.  This makes rank 8
        # available first when emptying the cemetery in its board-nearest order.
        free_slots.sort(key=self._slot_distance_from_board, reverse=True)
        for token, slot in zip(board_tokens, free_slots):
            append_transfer(token, ("slot", slot), "clear_board")

        rank_order = {8: 0, 7: 1, 2: 2, 1: 3}
        slot_tokens = [
            token for token, location in locations.items()
            if location[0] == "slot" and targets.get(token, location) != location
        ]
        # Initial positions only use ranks 8, 7, 2 and 1.  Within each rank,
        # take the board-nearest cemetery row first.
        slot_tokens.sort(key=lambda token: (
            rank_order.get(
                chess.square_rank(chess.parse_square(str(targets[token][1]))) + 1,
                99,
            ) if targets[token][0] == "square" else 100,
            self._slot_distance_from_board(int(locations[token][1])),
            chess.square_file(chess.parse_square(str(targets[token][1])))
            if targets[token][0] == "square" else int(targets[token][1]),
        ))
        for token in slot_tokens:
            append_transfer(token, targets[token], "restore_initial")

        return plan

    def _build_graveyard_restore_plan(self) -> tuple[list[dict], list[dict], list[int], list[int]]:
        """Plan collision-free returns of graveyard pieces whose initial squares are empty."""
        locations, targets = self._track_reset_identities()
        plan: list[dict] = []
        restored_slots: list[int] = []
        returned_reserves: list[int] = []
        rank_order = {8: 0, 7: 1, 2: 2, 1: 3}

        def occupied_squares_now() -> set[str]:
            return {str(val) for kind, val in locations.values() if kind == "square"}

        def occupied_slots_now() -> set[int]:
            return {int(val) for kind, val in locations.values() if kind == "slot"}

        def append_transfer(token: str, destination: tuple[str, str | int], phase: str) -> None:
            origin = locations[token]
            plan.append({
                "type": "transfer",
                "action": "restore_graveyard",
                "reset_phase": phase,
                "piece": token,
                "waypoints": [
                    self._reset_location_waypoint(origin),
                    self._reset_location_waypoint(destination),
                ],
            })
            locations[token] = destination

        progressed = True
        while progressed:
            progressed = False
            candidates = [
                token for token, loc in locations.items()
                if loc[0] == "slot"
                and int(loc[1]) < GRAVEYARD_TOTAL_SLOTS
                and targets.get(token, loc)[0] == "square"
                and targets.get(token, loc) != loc
            ]
            candidates.sort(key=lambda token: (
                rank_order.get(
                    chess.square_rank(chess.parse_square(str(targets[token][1]))) + 1,
                    99,
                ),
                self._slot_distance_from_board(int(locations[token][1])),
                chess.square_file(chess.parse_square(str(targets[token][1]))),
            ))
            for token in candidates:
                src_slot = int(locations[token][1])
                dst_sq = str(targets[token][1])
                if dst_sq in occupied_squares_now():
                    continue
                append_transfer(token, ("square", dst_sq), "restore_from_graveyard")
                restored_slots.append(src_slot)
                progressed = True

            # If a promotion pawn left a reserve slot, return that reserve piece from the board.
            for slot in sorted(INITIAL_RESERVE_PIECE_TYPES):
                reserve_token = f"reserve:{slot}"
                if (reserve_token in locations
                        and locations[reserve_token][0] == "square"
                        and slot not in occupied_slots_now()):
                    append_transfer(reserve_token, ("slot", slot), "restore_reserve")
                    returned_reserves.append(slot)
                    progressed = True

        skipped = [
            {
                "piece": token,
                "slot": int(loc[1]),
                "target_square": str(targets[token][1]),
                "reason": "target_occupied",
            }
            for token, loc in sorted(
                locations.items(), key=lambda item: (str(item[1][0]), str(item[1][1]))
            )
            if loc[0] == "slot"
            and int(loc[1]) < GRAVEYARD_TOTAL_SLOTS
            and targets.get(token, loc)[0] == "square"
        ]
        return plan, skipped, sorted(set(restored_slots)), sorted(set(returned_reserves))

    def restore_graveyard_pieces(self, *, dry_run: bool = False) -> dict:
        """Return tracked graveyard pieces whose starting squares are currently empty."""
        with self.lock:
            if self.reset_pending_id is not None:
                return {"status": "scheduled", "command_id": self.reset_pending_id}
            if self.pending or self.homing_id or self.anchor_pending_id or self.error:
                raise SessionError("Resolve the current board operation or error before restoring graveyard")
            if not getattr(self.settings, "printer_enabled", False) and not dry_run:
                raise SessionError("Printer bridge is disabled")
            if not getattr(self.settings, "motion_calibrated", False) and not dry_run:
                raise SessionError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")
            commands, skipped, restored_slots, returned_reserves = self._build_graveyard_restore_plan()
            if dry_run:
                return {
                    "status": "dry_run",
                    "transfers": commands,
                    "count": len(commands),
                    "restored_slots": restored_slots,
                    "returned_reserves": returned_reserves,
                    "skipped": skipped,
                }
            if not commands:
                return {
                    "status": "nothing_to_restore",
                    "transfers": [],
                    "count": 0,
                    "skipped": skipped,
                }
            command_id = uuid4().hex
            self.reset_pending_id = command_id
            self.reset_scope = "graveyard"
            self.graveyard_restore_pending = {
                "restored_slots": restored_slots,
                "returned_reserves": returned_reserves,
                "skipped": skipped,
            }
            self.reset_state = "executing"
            self._save()
            command = {
                "event_type": "motor_command",
                "type": "reset_board",
                "reset_scope": "graveyard",
                "board_id": self.settings.board_id,
                "command_id": command_id,
                "transfers": commands,
            }
            try:
                self.motor_publish(command)
            except Exception as exc:
                self.reset_pending_id = None
                self.reset_scope = None
                self.graveyard_restore_pending = None
                self.reset_state = "failed"
                self.error = f"Could not publish graveyard restore: {exc}"
                self._save()
                raise SessionError(self.error) from exc
            return {
                "status": "scheduled",
                "command_id": command_id,
                "transfers": len(commands),
                "restored_slots": restored_slots,
                "returned_reserves": returned_reserves,
                "skipped": skipped,
            }

    def on_game_ended(self, reason: str = "game_over") -> dict | None:
        """Optionally return graveyard pieces to empty home squares when a game ends."""
        if not getattr(self.settings, "auto_restore_graveyard", False):
            return None
        try:
            return self.restore_graveyard_pieces()
        except (SessionError, ValueError) as exc:
            return {"status": "skipped", "reason": str(exc)}

    def reset_board_physically(self, *, dry_run: bool = False) -> dict:
        """Return tracked pieces to their starting squares and run the physical plan."""
        with self.lock:
            if self.reset_pending_id is not None:
                return {"status": "scheduled", "command_id": self.reset_pending_id}
            if self.pending or self.homing_id or self.error:
                raise SessionError("Resolve the current board operation or error before reset")
            if not self.history and self.board == chess.Board():
                return {"status": "already_initial", "transfers": [], "count": 0}
            if not getattr(self.settings, "printer_enabled", False) and not dry_run:
                raise SessionError("Printer bridge is disabled")
            if not getattr(self.settings, "motion_calibrated", False) and not dry_run:
                raise SessionError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")
            commands = self._build_board_reset_plan()
            if dry_run:
                return {"status": "dry_run", "transfers": commands, "count": len(commands)}
            command_id = uuid4().hex
            self.reset_pending_id = command_id
            self.reset_scope = "full"
            self.graveyard_restore_pending = None
            self.reset_state = "executing"
            self._save()
            command = {
                "event_type": "motor_command",
                "type": "reset_board",
                "board_id": self.settings.board_id,
                "command_id": command_id,
                "transfers": commands,
            }
            try:
                self.motor_publish(command)
            except Exception as exc:
                self.reset_pending_id = None
                self.reset_state = "failed"
                self.error = f"Could not publish physical board reset: {exc}"
                self._save()
                raise SessionError(self.error) from exc
            return {"status": "scheduled", "command_id": command_id, "transfers": len(commands)}

    def reset_board(self, *, dry_run: bool = False) -> dict:
        """Explicit physical reset requested by an operator."""
        return self.reset_board_physically(dry_run=dry_run)

    def _maybe_auto_reset_board(self) -> None:
        if (getattr(self.settings, "auto_restore_graveyard", False)
                and self.board.is_game_over(claim_draw=True)):
            self.on_game_ended("game_over")

    def receive_sensors(self, message: dict) -> None:
        if message.get("event_type") != "occupancy" or message.get("board_id") != self.settings.board_id:
            raise SessionError("Unexpected sensor event")
        squares = message.get("occupied")
        if not isinstance(squares, list) or len(squares) > 64 or len(squares) != len(set(squares)):
            raise SessionError("Malformed occupancy list")
        if not all(isinstance(s, str) and s in chess.SQUARE_NAMES for s in squares):
            raise SessionError("Invalid occupancy square")
        notification = None
        with self.lock:
            boot = message.get("boot_id")
            seq = message.get("sequence", 0)
            if not isinstance(seq, int) or seq < 0:
                raise SessionError("Invalid sensor sequence")
            if boot != self.boot_id:
                self.boot_id = boot; self.sensor_sequence = -1
            if seq <= self.sensor_sequence:
                return
            self.sensor_sequence = seq
            self.sensors = set(squares)
            if self.pending and self.pending["state"] == "awaiting_sensors":
                notification = self._try_finalize()
        if notification:
            self.on_human_move(*notification)

    def _is_local_turn(self) -> bool:
        color = chess.WHITE if self.board_color == "white" else chess.BLACK
        return self.mode == "local" or self.board.turn == color

    def _ensure_local_turn(self):
        if not self._is_local_turn():
            raise SessionError("It is not the local player's turn")

    def _ensure_physical_motion_enabled(self):
        if not getattr(self.settings, "printer_enabled", False):
            raise SessionError("Printer bridge is disabled")
        if not getattr(self.settings, "motion_calibrated", False):
            raise SessionError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")

    def _parse_legal_move(self, uci: str, source: str) -> chess.Move:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as exc:
            raise SessionError("Invalid UCI move") from exc
        if move not in self.board.legal_moves:
            raise SessionError(f"Illegal {source} move: {uci}")
        return move

    def _record_local_capture(self, move: chess.Move) -> None:
        if not self.board.is_capture(move):
            return
        captured_square = move.to_square
        if self.board.is_en_passant(move):
            captured_square += -8 if self.board.turn == chess.WHITE else 8
        piece = self.board.piece_at(captured_square)
        slot = self._next_free_graveyard_slot()
        if piece is None or slot >= GRAVEYARD_TOTAL_SLOTS:
            raise SessionError("No tracked cemetery slot is available for this capture")
        self.graveyard_inventory[slot] = {
            "piece_type": chess.piece_name(piece.piece_type),
            "color": chess.COLOR_NAMES[piece.color],
            "source_square": chess.square_name(captured_square),
            "move_uci": move.uci(),
            "source": "capture",
            "status": "placed",
        }
        self.capture_slot = self._next_free_graveyard_slot()

    def _record_local_promotion(self, move: chess.Move) -> None:
        if move.promotion is None:
            return
        pawn = self.board.piece_at(move.from_square)
        if pawn is None:
            raise SessionError("Promotion source square has no tracked pawn")
        promoted_type = chess.piece_name(move.promotion)
        color = chess.COLOR_NAMES[pawn.color]
        for slot, item in sorted(self.graveyard_inventory.items()):
            if (slot < GRAVEYARD_TOTAL_SLOTS
                    and item.get("piece_type") == promoted_type
                    and item.get("color") == color
                    and item.get("status") in {"available", "placed"}
                    and slot not in self.promotion_reserve_uncertain_slots
                    and slot not in self.promotion_reserve_in_transit_slots):
                pawn_entry = {
                    "piece_type": "pawn",
                    "color": color,
                    "source_square": chess.square_name(move.from_square),
                    "move_uci": move.uci(),
                    "source": "promotion_pawn",
                    "status": "placed",
                    "replaced_piece": dict(item),
                }
                self.graveyard_inventory[slot] = pawn_entry
                self.promotion_reserve_used_slots.add(slot)
                return
        raise SessionError(
            f"No tracked {color} {promoted_type} reserve is available for this promotion"
        )

    def confirm_human(self, uci: str | None = None) -> dict:
        """The physical end-of-move signal can come from an optional button or HTTP."""
        with self.lock:
            if self.pending or self.homing_id or self.error:
                raise SessionError("Board is busy or in an error state")
            if self.sensors is None:
                raise SessionError("No physical sensor snapshot received")
            self._ensure_local_turn()
            move, candidates = resolve_occupancy(self.board, self.sensors, uci)
            if move is None:
                return {"status": "ambiguous" if candidates else "unrecognized",
                        "candidates": candidates}
            event = encode_move(self.board, move, self.settings.board_id)
            self._record_local_capture(move)
            self._record_local_promotion(move)
            self.board.push(move); self.history.append(move.uci())
            self._save()
        # External network actions outside lock to preserve MQTT callback responsiveness.
        self.on_human_move(move.uci(), event)
        self._maybe_auto_reset_board()
        return {"status": "accepted", "uci": move.uci(), "event": event}

    def accept_vision_move(self, uci: str, before_fen: str | None) -> dict:
        """Commit a local move already made by hand and observed by the camera."""
        if before_fen is None:
            raise SessionError("Vision moves require the matching pre-move FEN")
        with self.lock:
            if self.pending or self.homing_id or self.error:
                raise SessionError("Board busy or must be inspected")
            self._ensure_local_turn()
            if before_fen != self.board.fen():
                raise SessionError("Vision and printer board positions do not match")
            move = self._parse_legal_move(uci, "vision")
            event = encode_move(self.board, move, self.settings.board_id)
            self._record_local_capture(move)
            self._record_local_promotion(move)
            self.board.push(move)
            self.history.append(move.uci())
            self._save()
        self.on_human_move(move.uci(), event)
        self._maybe_auto_reset_board()
        return {"status": "accepted", "uci": move.uci(), "event": event}

    def accept_voice_move(self, uci: str) -> dict:
        """Schedule a local spoken move on the printer, then publish it on completion."""
        return self.accept_external(uci, "voice")

    def _queue_command(self) -> tuple[str, dict] | None:
        pending = self.pending
        if pending is None:
            return None
        if pending["index"] >= len(pending["commands"]):
            pending["state"] = "awaiting_sensors"
            return self._try_finalize()
        cmd = dict(pending["commands"][pending["index"]])
        cmd["command_id"] = uuid4().hex
        cmd["board_id"] = self.settings.board_id
        cmd["event_type"] = "motor_command"
        cmd["park_after"] = pending["index"] == len(pending["commands"]) - 1
        pending["command_id"] = cmd["command_id"]
        pending["state"] = "executing"
        self._save()  # Crash marker before the external physical side effect.
        self.motor_publish(cmd)
        return None

    def accept_external(
        self, uci: str, source: str, *, vision_before_fen: str | None = None
    ) -> dict:
        """Schedule physical moves from voice or rivals after validating their UCI.

        Local vision moves are committed without motion. The vision bridge requires
        a matching pre-move FEN and confirms the post-move FEN after motion.
        """
        if source == "vision":
            with self.lock:
                local_vision_move = self._is_local_turn()
            if local_vision_move:
                return self.accept_vision_move(uci, vision_before_fen)

        with self.lock:
            if self.pending or self.homing_id or self.error:
                raise SessionError("Board busy or must be inspected")
            if source == "voice":
                self._ensure_local_turn()
            self._ensure_physical_motion_enabled()
            if vision_before_fen is None:
                if self.sensors is None or self.sensors != occupied_squares(self.board):
                    raise SessionError("Hardware not synchronized; no remote motion allowed")
                planning_occupied = self.sensors
                verification = "sensors"
            else:
                if vision_before_fen != self.board.fen():
                    raise SessionError("Vision and printer board positions do not match")
                planning_occupied = occupied_squares(self.board)
                verification = "vision"
            move = self._parse_legal_move(uci, source)
            event = encode_move(self.board, move, self.settings.board_id)
            promotion_piece = None
            promotion_reserve_slot = None
            if move.promotion and getattr(self.settings, "promotion_auto_enabled", False):
                moving_piece = self.board.piece_at(move.from_square)
                if moving_piece is None:
                    raise SessionError("Promotion source square has no piece")
                moving_color = chess.COLOR_NAMES[moving_piece.color]
                promotion_piece = chess.piece_name(move.promotion)
                promotion_reserve_slot = next(
                    (
                        slot for slot, item in sorted(self.graveyard_inventory.items())
                        if slot < GRAVEYARD_TOTAL_SLOTS
                        and item["piece_type"] == promotion_piece
                        and item["color"] == moving_color
                        and item["status"] in {"available", "placed"}
                        and slot not in self.promotion_reserve_uncertain_slots
                        and slot not in self.promotion_reserve_in_transit_slots
                    ),
                    None,
                )
                if promotion_reserve_slot is None:
                    promotion_piece = None
            available_graveyard_slots = [
                slot for slot in range(GRAVEYARD_TOTAL_SLOTS)
                if slot not in self.graveyard_inventory
                and slot not in self.graveyard_untracked_slots
            ]
            board_z_delta_rank8_mm = getattr(self.settings, "board_z_delta_rank8_mm", 0.0)
            graveyard_z_mm = getattr(self.settings, "graveyard_z_mm", None)
            board_z_row1_mm = (
                self.settings.effective_z_grab_height
                if board_z_delta_rank8_mm != 0.0 or graveyard_z_mm is not None
                else None
            )
            commands = plan_actions(event["atomic_actions"], planning_occupied,
                                    allow_offboard=self.settings.allow_offboard,
                                    available_graveyard_slots=available_graveyard_slots,
                                    overhead=True,
                                    cell_size_mm=getattr(self.settings, "cell_size_mm", 27.43),
                                    cell_size_x_mm=getattr(
                                        self.settings, "effective_cell_size_x_mm",
                                        getattr(self.settings, "cell_size_mm", 27.428571),
                                    ),
                                    cell_size_y_mm=getattr(
                                        self.settings, "effective_cell_size_y_mm",
                                        getattr(self.settings, "cell_size_mm", 26.857143),
                                    ),
                                    graveyard_row_y_mm=(
                                        getattr(self.settings, "graveyard_row1_y_mm", 241.0),
                                        getattr(self.settings, "graveyard_row2_y_mm", 272.0),
                                        getattr(self.settings, "graveyard_row3_y_mm", 297.0),
                                    ),
                                    origin_x_mm=getattr(self.settings, "board_origin_x_mm", -6.014286),
                                    origin_y_mm=getattr(self.settings, "board_origin_y_mm", 1.571429),
                                    board_color=self.board_color,
                                    board_z_row1_mm=board_z_row1_mm,
                                    board_z_delta_rank8_mm=board_z_delta_rank8_mm,
                                    graveyard_z_mm=graveyard_z_mm,
                                    graveyard_first_x_mm=getattr(self.settings, "graveyard_first_x_mm", 7.7),
                                    graveyard_step_x_mm=getattr(self.settings, "graveyard_step_x_mm", 18.0),
                                    graveyard_columns=getattr(self.settings, "graveyard_columns", 12),
                                    graveyard_rows=getattr(self.settings, "graveyard_rows", 3),
                                    graveyard_side=getattr(self.settings, "graveyard_side", "back"),
                                    board_border_y_mm=getattr(self.settings, "board_border_y_mm", 0.0),
                                    graveyard_gap_y_mm=getattr(self.settings, "graveyard_gap_y_mm", 24.571429),
                                    graveyard_step_y_mm=getattr(self.settings, "graveyard_step_y_mm", 25.0),
                                    graveyard_piece_radius_mm=getattr(self.settings, "graveyard_piece_radius_mm", 7.7),
                                    fork_approach_mm=getattr(self.settings, "fork_approach_mm", 27.5),
                                    fork_release_retreat_y_mm=getattr(
                                        self.settings, "fork_release_retreat_y_mm", 12.0
                                    ),
                                    x_min_mm=getattr(self.settings, "motion_x_min_mm", 0.0),
                                    x_max_mm=getattr(self.settings, "motion_x_max_mm", 218.0),
                                    y_min_mm=getattr(self.settings, "motion_y_min_mm", 0.0),
                                    y_max_mm=getattr(self.settings, "motion_y_max_mm", 300.0),
                                    promotion_piece=promotion_piece,
                                    promotion_reserve_slot=promotion_reserve_slot)
            if not commands:
                raise SessionError("Empty motion plan")
            graveyard_entries = {}
            promotion_pawn_entry = None
            removal_index = 0
            for command in commands:
                action = command.get("action")
                if action == "capture":
                    if removal_index >= len(event["atomic_actions"]["removals"]):
                        raise SessionError("Capture plan does not match the move's removed pieces")
                    source_square = event["atomic_actions"]["removals"][removal_index]["at"]
                    removal_index += 1
                    piece = self.board.piece_at(chess.parse_square(source_square))
                elif action == "promotion_pawn":
                    source_square = chess.square_name(move.from_square)
                    piece = self.board.piece_at(move.from_square)
                else:
                    continue
                slot = command["waypoints"][-1].get("slot")
                if piece is None or type(slot) is not int or not 0 <= slot < GRAVEYARD_TOTAL_SLOTS:
                    raise SessionError("Capture plan has invalid graveyard inventory metadata")
                entry = {
                    "piece_type": chess.piece_name(piece.piece_type),
                    "color": chess.COLOR_NAMES[piece.color],
                    "source_square": source_square,
                    "move_uci": move.uci(),
                    "source": "capture" if action == "capture" else "promotion_pawn",
                    "status": "in_transit",
                }
                if action == "promotion_pawn":
                    if slot != promotion_reserve_slot:
                        raise SessionError("Promotion pawn must replace the selected reserve's slot")
                    promotion_pawn_entry = entry
                else:
                    graveyard_entries[slot] = entry
            if removal_index != len(event["atomic_actions"]["removals"]):
                raise SessionError("Move capture list does not match the physical plan")
            promotion_reserve_entry = None
            if promotion_reserve_slot is not None:
                reserve = self.graveyard_inventory.get(promotion_reserve_slot)
                if (reserve is None or promotion_pawn_entry is None
                        or reserve["piece_type"] != promotion_piece
                        or reserve["color"] != moving_color
                        or reserve["status"] not in {"available", "placed"}):
                    raise SessionError("Selected promotion stock changed during planning")
                promotion_reserve_entry = dict(reserve)
            expected = self.board.copy(stack=False)
            expected.push(move)
            self.pending = {"move": move, "source": source, "event": event,
                            "needs_piece_swap": bool(move.promotion and promotion_reserve_slot is None),
                            "promotion_ack": promotion_reserve_slot is not None,
                            "promotion_reserve_slot": promotion_reserve_slot,
                            "promotion_pawn_entry": promotion_pawn_entry,
                            "promotion_reserve_entry": promotion_reserve_entry,
                            "graveyard_slots": sorted(graveyard_entries),
                            "commands": commands, "index": 0,
                            "expected": occupied_squares(expected),
                            "verification": verification, "vision_confirmed": False,
                            "state": "queued", "command_id": None}
            self.graveyard_inventory.update(graveyard_entries)
            if promotion_reserve_slot is not None:
                reserve = dict(self.graveyard_inventory[promotion_reserve_slot])
                reserve["status"] = "in_transit"
                reserve["pending_replacement"] = promotion_pawn_entry
                self.graveyard_inventory[promotion_reserve_slot] = reserve
                self.promotion_reserve_in_transit_slots.add(promotion_reserve_slot)
            self.capture_slot = self._next_free_graveyard_slot()
            try:
                self._queue_command()
            except Exception as exc:
                self._mark_pending_inventory_needs_inspection()
                self.error = f"Motor command publish failed: {exc}"
                self.pending["state"] = "error"
                self._save()
                raise SessionError(self.error) from exc
            return {"status": "scheduled", "uci": uci, "transfers": len(commands)}

    def accept_remote_event(self, event: dict) -> dict:
        with self.lock:
            move = decode_move(self.board, event)
            color = chess.WHITE if self.board_color == "white" else chess.BLACK
            if self.board.turn == color:
                raise SessionError("A remote message cannot play the local player's turn")
        return self.accept_external(move.uci(), "remote")

    def anchor_from_a1(
        self,
        x_mm: float | None = None,
        y_mm: float | None = None,
        z_mm: float | None = None,
        *,
        set_kinematic_position: bool = False,
        release_and_park: bool = True,
    ) -> dict:
        """Anchor all runtime coordinates from the rook neck position on a1 (in memory only)."""
        with self.lock:
            if self.pending or self.homing_id or self.anchor_pending_id or self.error:
                raise SessionError("Board is busy or in error state")
            if release_and_park:
                self._ensure_physical_motion_enabled()
            if x_mm is None or y_mm is None or z_mm is None:
                if self.position_reader is None:
                    raise SessionError(
                        "No live toolhead position reader configured; provide x_mm, y_mm, z_mm"
                    )
                x_mm, y_mm, z_mm = self.position_reader()
            a1_x, a1_y, a1_z = float(x_mm), float(y_mm), float(z_mm)
            anchored = derive_settings_from_a1(self.settings, a1_x, a1_y, a1_z)
            self.settings = anchored
            self.a1_anchor = {
                "x_mm": round(a1_x, 2),
                "y_mm": round(a1_y, 2),
                "z_mm": round(a1_z, 2),
                "park_x_mm": anchored.park_x_mm,
                "park_y_mm": anchored.vision_park_y_mm,
                "park_z_mm": anchored.vision_park_z_mm,
                "retreat_y_mm": anchored.fork_release_retreat_y_mm,
                "persisted": False,
            }
            command_id = uuid4().hex
            if release_and_park:
                self.anchor_pending_id = command_id
            try:
                self.motor_publish({
                    "event_type": "motor_command",
                    "board_id": self.settings.board_id,
                    "command_id": command_id,
                    "type": "anchor_a1",
                    "x_mm": a1_x,
                    "y_mm": a1_y,
                    "z_mm": a1_z,
                    "set_kinematic_position": set_kinematic_position,
                    "release_and_park": release_and_park,
                })
            except Exception as exc:
                self.anchor_pending_id = None
                raise SessionError(f"Could not publish A1 anchor command: {exc}") from exc
            return {
                "status": "anchoring" if release_and_park else "anchored",
                "command_id": command_id,
                "a1_anchor": dict(self.a1_anchor),
            }

    def start_homing(self) -> dict:
        """Explicit operator request; firmware handles physical endstop timeouts."""
        with self.lock:
            if self.pending or self.homing_id or self.error:
                raise SessionError("Board is busy or in error state")
            cid = uuid4().hex
            self.homing_id = cid
            self.homing_state = "executing"
            try:
                self.motor_publish({"event_type": "motor_command", "board_id": self.settings.board_id,
                                    "command_id": cid, "type": "home"})
            except Exception as exc:
                self.homing_id = None
                self.homing_state = "failed"
                raise SessionError(f"Could not publish homing: {exc}") from exc
            return {"status": "homing_requested", "command_id": cid}

    def receive_motor_status(self, value: dict):
        notification = None
        with self.lock:
            if self.anchor_pending_id is not None and value.get("command_id") == self.anchor_pending_id:
                if value.get("state") == "completed":
                    self.anchor_pending_id = None
                elif value.get("state") in {"error", "rejected"}:
                    self.anchor_pending_id = None
                    self.error = "A1 anchor failed: " + str(value.get("detail", "unknown"))[:180]
                return
            if self.homing_id is not None and value.get("command_id") == self.homing_id:
                if value.get("state") == "completed":
                    self.homing_state = "completed"; self.homing_id = None
                elif value.get("state") in {"error", "rejected"}:
                    self.homing_state = "failed"; self.homing_id = None
                    self.error = "Homing failed: " + str(value.get("detail", "unknown"))[:180]
                return
            if (self.reset_pending_id is not None
                    and value.get("command_id") == self.reset_pending_id):
                if value.get("state") == "accepted":
                    return
                if value.get("state") in {"error", "rejected"}:
                    self.reset_state = "failed"
                    self.reset_pending_id = None
                    self.reset_scope = None
                    self.graveyard_restore_pending = None
                    self.error = "Physical board reset failed: " + str(
                        value.get("detail", "unknown")
                    )[:180]
                    self._save()
                elif value.get("state") == "completed":
                    if self.reset_scope == "graveyard" and self.graveyard_restore_pending is not None:
                        meta = self.graveyard_restore_pending
                        for slot in meta.get("restored_slots", []):
                            self.graveyard_inventory.pop(slot, None)
                            self.promotion_reserve_used_slots.discard(slot)
                        for slot in meta.get("returned_reserves", []):
                            if slot in INITIAL_RESERVE_PIECE_TYPES:
                                self.graveyard_inventory[slot] = {
                                    "piece_type": INITIAL_RESERVE_PIECE_TYPES[slot],
                                    "color": INITIAL_RESERVE_COLORS[slot],
                                    "source": "initial_reserve",
                                    "status": "available",
                                }
                                self.promotion_reserve_used_slots.discard(slot)
                        self.capture_slot = self._next_free_graveyard_slot()
                        self.sensors = None
                        self.reset_state = "idle" if meta.get("skipped") else "completed"
                        self.reset_pending_id = None
                        self.reset_scope = None
                        self.graveyard_restore_pending = None
                        self._save()
                        return
                    self.board = chess.Board()
                    self.history = []
                    self.graveyard_inventory = _initial_graveyard_inventory()
                    self.graveyard_untracked_slots.clear()
                    self.promotion_reserve_used_slots.clear()
                    self.promotion_reserve_uncertain_slots.clear()
                    self.promotion_reserve_in_transit_slots.clear()
                    self.capture_slot = self._next_free_graveyard_slot()
                    self.sensors = None
                    self.reset_pending_id = None
                    self.reset_scope = None
                    self.graveyard_restore_pending = None
                    self.reset_state = "completed"
                    self._save()
                return
            if not self.pending or value.get("command_id") != self.pending.get("command_id"):
                return
            state = value.get("state")
            if state == "accepted":
                return
            if state in ("error", "rejected"):
                self._mark_pending_inventory_needs_inspection()
                self.error = "Motor failed: " + str(value.get("detail", "unknown"))[:180]
                self.pending["state"] = "error"
                self._save()
            elif state == "completed":
                self.pending["index"] += 1
                try:
                    notification = self._queue_command()
                except Exception as exc:
                    self._mark_pending_inventory_needs_inspection()
                    self.error = f"Failed to publish next transfer: {exc}"
                    self.pending["state"] = "error"
                    self._save()
        if notification:
            self.on_human_move(*notification)

    def _mark_pending_inventory_needs_inspection(self):
        if self.pending is None:
            return
        for slot in self.pending.get("graveyard_slots", []):
            item = self.graveyard_inventory.get(slot)
            if item is not None and item["status"] == "in_transit":
                item["status"] = "needs_inspection"
        reserve_slot = self.pending.get("promotion_reserve_slot")
        if reserve_slot is not None and reserve_slot in self.promotion_reserve_in_transit_slots:
            self.promotion_reserve_in_transit_slots.remove(reserve_slot)
            self.promotion_reserve_uncertain_slots.add(reserve_slot)
            reserve = self.graveyard_inventory.get(reserve_slot)
            if reserve is not None:
                reserve["status"] = "needs_inspection"

    def _try_finalize(self) -> tuple[str, dict] | None:
        if not self.pending or self.pending["state"] not in {"awaiting_sensors", "awaiting_promotion_confirmation"}:
            return None
        if self.pending.get("verification") == "vision":
            if not self.pending.get("vision_confirmed"):
                return None
        elif self.sensors != self.pending["expected"]:
            return None  # Wait for a new stable snapshot; never guess.
        if self.pending.get("needs_piece_swap") and not self.pending.get("promotion_ack"):
            # A3144 cannot identify physical piece type. Human must replace pawn.
            self.pending["state"] = "awaiting_promotion_confirmation"
            return None
        pending = self.pending
        reserve_slot = pending.get("promotion_reserve_slot")
        pawn_entry = pending.get("promotion_pawn_entry")
        if reserve_slot is not None and pawn_entry is None:
            raise SessionError("Promotion plan is missing its pawn inventory entry")
        move = pending["move"]
        self.board.push(move); self.history.append(move.uci())
        for slot in pending.get("graveyard_slots", []):
            self.graveyard_inventory[slot]["status"] = "placed"
        if reserve_slot is not None:
            pawn_entry["status"] = "placed"
            reserve_entry = pending.get("promotion_reserve_entry")
            if reserve_entry is not None:
                pawn_entry["replaced_piece"] = reserve_entry
            self.graveyard_inventory[reserve_slot] = pawn_entry
            self.promotion_reserve_in_transit_slots.discard(reserve_slot)
            self.promotion_reserve_uncertain_slots.discard(reserve_slot)
        self.capture_slot = self._next_free_graveyard_slot()
        self.pending = None
        self._save()
        self._maybe_auto_reset_board()
        if pending["source"] == "voice":
            return move.uci(), pending["event"]
        return None

    def confirm_vision_move(self, uci: str, after_fen: str) -> dict:
        """Finalize a printer move only after the camera confirms its resulting FEN."""
        with self.lock:
            if not self.pending or self.pending.get("verification") != "vision":
                raise SessionError("No vision-verified printer move is pending")
            if self.pending["state"] != "awaiting_sensors":
                raise SessionError("Printer transfer has not completed")
            move = self.pending["move"]
            if uci != move.uci():
                raise SessionError("Camera confirmation does not match the pending UCI move")
            expected_board = self.board.copy(stack=False)
            expected_board.push(move)
            if after_fen != expected_board.fen():
                raise SessionError("Camera-confirmed position does not match the pending move")
            self.pending["vision_confirmed"] = True
            if self.pending.get("needs_piece_swap"):
                self.pending["promotion_ack"] = True
            self._try_finalize()
            return self.status()

    def confirm_promotion_swap(self):
        """Explicit user attestation: promoted pawn was replaced with correct piece."""
        with self.lock:
            if not self.pending or not self.pending.get("needs_piece_swap"):
                raise SessionError("No promotion requires a physical piece replacement")
            if self.pending["state"] != "awaiting_promotion_confirmation":
                raise SessionError("Finish motor movement and verify occupied squares first")
            self.pending["promotion_ack"] = True
            notification = self._try_finalize()
            result = self.status()
        if notification:
            self.on_human_move(*notification)
        return result

    def clear_error_after_inspection(self):
        """Manual recovery only if physical board already matches official board."""
        with self.lock:
            if self.sensors is None or self.sensors != occupied_squares(self.board):
                raise SessionError("Resynchronize pieces manually before clearing the fault")
            self.pending = None; self.error = ""; self._save()
            if self.reset_state in {"failed", "needs_inspection"}:
                self.reset_state = "idle"
                self._save()

    def clear_graveyard_after_inspection(self):
        """Restore physical reserve stock and retain legacy manual inventory."""
        with self.lock:
            if self.pending or self.homing_id or self.error:
                raise SessionError("Resolve the current board error before clearing the graveyard")
            if self.sensors is None or self.sensors != occupied_squares(self.board):
                raise SessionError("Synchronize the board before clearing the graveyard")
            manual_inventory = {
                slot: item for slot, item in self.graveyard_inventory.items()
                if slot >= GRAVEYARD_TOTAL_SLOTS
            }
            manual_untracked = {
                slot for slot in self.graveyard_untracked_slots
                if slot >= GRAVEYARD_TOTAL_SLOTS
            }
            self.graveyard_inventory = {
                **_initial_graveyard_inventory(),
                **manual_inventory,
            }
            self.graveyard_untracked_slots = manual_untracked
            self.promotion_reserve_used_slots = {
                slot for slot in self.promotion_reserve_used_slots
                if slot >= GRAVEYARD_TOTAL_SLOTS
            }
            self.promotion_reserve_uncertain_slots = {
                slot for slot in self.promotion_reserve_uncertain_slots
                if slot >= GRAVEYARD_TOTAL_SLOTS
            }
            self.promotion_reserve_in_transit_slots = {
                slot for slot in self.promotion_reserve_in_transit_slots
                if slot >= GRAVEYARD_TOTAL_SLOTS
            }
            self.capture_slot = self._next_free_graveyard_slot()
            self._save()

    def reset_new_game(self):
        with self.lock:
            if self.pending or self.homing_id or self.reset_pending_id:
                raise SessionError("Cannot reset while motors are active")
            if self.sensors != occupied_squares(chess.Board()):
                raise SessionError("Set up all 32 pieces and re-scan before resetting")
            self.board = chess.Board(); self.history = []; self.error = ""
            self.capture_slot = self._next_free_graveyard_slot()
            self._save()
