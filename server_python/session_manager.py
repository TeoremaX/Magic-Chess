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
from server_python.occupancy import occupied_squares, classify, candidate_moves
from server_python.path_planner import plan_actions, PathUnavailable
from server_python.protocol import make_move_event, event_to_uci


class SessionError(RuntimeError):
    pass


class GameSession:
    def __init__(self, settings, *, motor_publish=None, on_human_move=None):
        self.settings = settings
        self.lock = RLock()
        self.board = chess.Board()
        self.history: list[str] = []
        self.sensors: set[str] | None = None
        self.sensor_sequence = -1
        self.boot_id = None
        self.pending: dict | None = None
        self.error = ""
        self.capture_slot = 0
        self.motor_publish = motor_publish or (lambda msg: None)
        self.on_human_move = on_human_move or (lambda uci, event: None)
        self.mode = settings.mode
        self._load()

    def _load(self):
        path = Path(self.settings.storage_file)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        board = chess.Board()
        for move in data.get("moves", []):
            board.push_uci(move)  # Throws if tampered/invalid; never reset silently.
        self.board, self.history = board, list(data.get("moves", []))
        self.capture_slot = int(data.get("capture_slot", 0))
        self.mode = data.get("mode", self.mode)
        if data.get("motion_in_flight"):
            self.error = "Previous process stopped during a physical command; manual inspection required"

    def _save(self):
        path = Path(self.settings.storage_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps({"moves": self.history, "capture_slot": self.capture_slot,
                                   "mode": self.mode,
                                   "motion_in_flight": self.pending is not None}, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def status(self) -> dict:
        with self.lock:
            observed = self.sensors
            return {
                "mode": self.mode, "fen": self.board.fen(), "moves": list(self.history),
                "turn": "white" if self.board.turn else "black",
                "outcome": str(self.board.outcome(claim_draw=True)) if self.board.is_game_over(claim_draw=True) else None,
                "sensor_connected": observed is not None,
                "observed": sorted(observed) if observed is not None else None,
                "physical_sync": observed == occupied_squares(self.board) if observed is not None and self.pending is None else False,
                "occupancy": classify(self.board, observed) if observed is not None and self.pending is None else None,
                "pending": None if self.pending is None else {
                    "command_id": self.pending.get("command_id"),
                    "state": self.pending["state"],
                    "uci": self.pending["move"].uci(),
                    "remaining": len(self.pending["commands"]) - self.pending["index"]},
                "error": self.error,
            }

    def receive_sensors(self, message: dict) -> None:
        if message.get("event_type") != "occupancy" or message.get("board_id") != self.settings.board_id:
            raise SessionError("Unexpected sensor event")
        squares = message.get("occupied")
        if not isinstance(squares, list) or len(squares) > 64 or len(squares) != len(set(squares)):
            raise SessionError("Malformed occupancy list")
        if not all(isinstance(s, str) and s in chess.SQUARE_NAMES for s in squares):
            raise SessionError("Invalid occupancy square")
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
                self._try_finalize()

    def _ensure_local_turn(self):
        color = chess.WHITE if self.settings.board_color == "white" else chess.BLACK
        if self.mode != "local" and self.board.turn != color:
            raise SessionError("It is not the local player's turn")

    def confirm_human(self, uci: str | None = None) -> dict:
        """The physical end-of-move signal can come from an optional button or HTTP."""
        with self.lock:
            if self.pending or self.error:
                raise SessionError("Board is busy or in an error state")
            if self.sensors is None:
                raise SessionError("No physical sensor snapshot received")
            self._ensure_local_turn()
            possible = candidate_moves(self.board, self.sensors)
            if not possible:
                return {"status": "unrecognized", "candidates": []}
            matches = [m for m in possible if m.uci() == uci] if uci else possible
            if len(matches) != 1:
                return {"status": "ambiguous", "candidates": [m.uci() for m in possible]}
            move = matches[0]
            event = make_move_event(self.board, move, self.settings.board_id)
            self.board.push(move); self.history.append(move.uci())
            self._save()
        # External network actions outside lock to preserve MQTT callback responsiveness.
        self.on_human_move(move.uci(), event)
        return {"status": "accepted", "uci": move.uci(), "event": event}

    def _queue_command(self):
        pending = self.pending
        if pending is None:
            return
        if pending["index"] >= len(pending["commands"]):
            pending["state"] = "awaiting_sensors"
            self._try_finalize()
            return
        cmd = dict(pending["commands"][pending["index"]])
        cmd["command_id"] = uuid4().hex
        cmd["board_id"] = self.settings.board_id
        cmd["event_type"] = "motor_command"
        pending["command_id"] = cmd["command_id"]
        pending["state"] = "executing"
        self._save()  # Crash marker before the external physical side effect.
        self.motor_publish(cmd)

    def accept_external(self, uci: str, source: str) -> dict:
        """Schedule legal engine/remote/Lichess move without trusting external actions.

        A real sensor snapshot matching the PRE-move board is mandatory.
        """
        with self.lock:
            if self.pending or self.error:
                raise SessionError("Board busy or must be inspected")
            if self.sensors is None or self.sensors != occupied_squares(self.board):
                raise SessionError("Hardware not synchronized; no remote motion allowed")
            try:
                move = chess.Move.from_uci(uci)
            except ValueError as exc:
                raise SessionError("Invalid UCI move") from exc
            if move not in self.board.legal_moves:
                raise SessionError(f"Illegal external move: {uci}")
            event = make_move_event(self.board, move, self.settings.board_id)
            commands = plan_actions(event["atomic_actions"], self.sensors,
                                    allow_offboard=self.settings.allow_offboard,
                                    next_capture_slot=self.capture_slot)
            if not commands:
                raise SessionError("Empty motion plan")
            expected = self.board.copy(stack=False)
            expected.push(move)
            self.pending = {"move": move, "source": source, "event": event,
                            "commands": commands, "index": 0,
                            "expected": occupied_squares(expected),
                            "state": "queued", "command_id": None}
            try:
                self._queue_command()
            except Exception as exc:
                self.error = f"Motor command publish failed: {exc}"
                self.pending["state"] = "error"
                self._save()
                raise SessionError(self.error) from exc
            return {"status": "scheduled", "uci": uci, "transfers": len(commands)}

    def accept_remote_event(self, event: dict) -> dict:
        with self.lock:
            move = event_to_uci(self.board, event)
            color = chess.WHITE if self.settings.board_color == "white" else chess.BLACK
            if self.board.turn == color:
                raise SessionError("A remote message cannot play the local player's turn")
        return self.accept_external(move.uci(), "remote")

    def receive_motor_status(self, value: dict):
        with self.lock:
            if not self.pending or value.get("command_id") != self.pending.get("command_id"):
                return
            state = value.get("state")
            if state == "accepted":
                return
            if state in ("error", "rejected"):
                self.error = "Motor failed: " + str(value.get("detail", "unknown"))[:180]
                self.pending["state"] = "error"
                self._save()
            elif state == "completed":
                self.pending["index"] += 1
                try:
                    self._queue_command()
                except Exception as exc:
                    self.error = f"Failed to publish next transfer: {exc}"
                    self.pending["state"] = "error"
                    self._save()

    def _try_finalize(self):
        if not self.pending or self.pending["state"] != "awaiting_sensors":
            return
        if self.sensors != self.pending["expected"]:
            return  # Wait for a new stable snapshot; never guess.
        pending = self.pending
        move = pending["move"]
        self.board.push(move); self.history.append(move.uci())
        self.capture_slot += len(pending["event"]["atomic_actions"]["removals"])
        self.pending = None
        self._save()

    def clear_error_after_inspection(self):
        """Manual recovery only if physical board already matches official board."""
        with self.lock:
            if self.sensors is None or self.sensors != occupied_squares(self.board):
                raise SessionError("Resynchronize pieces manually before clearing the fault")
            self.pending = None; self.error = ""; self._save()

    def reset_new_game(self):
        with self.lock:
            if self.pending:
                raise SessionError("Cannot reset while motors are active")
            if self.sensors != occupied_squares(chess.Board()):
                raise SessionError("Set up all 32 pieces and re-scan before resetting")
            self.board = chess.Board(); self.history = []; self.error = ""
            self.capture_slot = 0; self._save()
