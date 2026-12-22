"""Hardware-free safety checks for the explicit two-phase board reset."""
from types import SimpleNamespace

import chess
import pytest

from server_python.printer_driver import MarlinPrinter, PrinterError
from server_python.config import Settings
from server_python.session_manager import GameSession, SessionError


def cfg(tmp_path):
    return SimpleNamespace(
        storage_file=str(tmp_path / "game.json"), board_id="reset", game_id="test",
        mode="local", board_color="white", printer_enabled=True, motion_calibrated=True,
        cell_size_mm=27.43, effective_cell_size_x_mm=27.428571, effective_cell_size_y_mm=26.857143,
        board_origin_x_mm=-6.014286, board_origin_y_mm=1.571429,
        graveyard_first_x_mm=7.7, graveyard_step_x_mm=18.0, graveyard_columns=12,
        graveyard_rows=3, graveyard_gap_y_mm=24.571429, graveyard_step_y_mm=25.0,
        graveyard_row1_y_mm=241.0, graveyard_row2_y_mm=272.0, graveyard_row3_y_mm=297.0,
        graveyard_piece_radius_mm=7.7, graveyard_side="back", board_border_x_mm=0.0,
        board_border_y_mm=0.0, motion_x_min_mm=0.0, motion_x_max_mm=218.0,
        motion_y_min_mm=0.0, motion_y_max_mm=300.0, motion_z_min_mm=0.0,
        motion_z_max_mm=380.0, board_surface_z_mm=0.0, board_z_delta_rank8_mm=-4.0,
        graveyard_z_mm=7.5, z_grab_height=15.0, effective_z_grab_height=15.0,
        z_travel_safe=55.0, z_lift_after_pick_mm=40.0,
    )


def location(wp):
    return ("slot", wp["slot"]) if "slot" in wp else ("square", wp["square"])


def test_reset_with_capture_aborts_safely_when_buffer_is_not_large_enough(tmp_path):
    published = []
    session = GameSession(cfg(tmp_path), motor_publish=published.append)
    for move in ("e2e4", "d7d5", "e4d5"):
        session.board.push_uci(move)
    session.history = ["e2e4", "d7d5", "e4d5"]
    session.graveyard_inventory[0] = {
        "piece_type": "pawn", "color": "black", "source_square": "d5",
        "move_uci": "e4d5", "source": "capture", "status": "placed",
    }
    with pytest.raises(SessionError, match="insufficient free physical slots"):
        session.reset_board(dry_run=True)
    assert not published


def test_reset_orders_board_clear_then_initial_rank_restore(tmp_path, monkeypatch):
    session = GameSession(cfg(tmp_path))
    monkeypatch.setattr("server_python.session_manager.GRAVEYARD_TOTAL_SLOTS", 36)
    monkeypatch.setattr(session, "_graveyard_xy", lambda slot: (10 + (slot % 12) * 17, 241 + (slot // 12) * 25))
    plan = session.reset_board(dry_run=True)["transfers"]
    clear = [t for t in plan if t["reset_phase"] == "clear_board"]
    restore = [t for t in plan if t["reset_phase"] == "restore_initial"]
    assert [int(t["waypoints"][0]["square"][1]) for t in clear] == sorted(
        int(t["waypoints"][0]["square"][1]) for t in clear
    )
    ranks = [int(t["waypoints"][1]["square"][1]) for t in restore]
    assert ranks == sorted(ranks, key={8: 0, 7: 1, 2: 2, 1: 3}.get)


def test_reset_breaks_blocked_square_cycle_via_cemetery(tmp_path, monkeypatch):
    session = GameSession(cfg(tmp_path))
    monkeypatch.setattr("server_python.session_manager.GRAVEYARD_TOTAL_SLOTS", 36)
    monkeypatch.setattr(session, "_graveyard_xy", lambda slot: (10 + (slot % 12) * 17, 241 + (slot // 12) * 25))
    session.board.push_uci("e2e4")
    session.history = ["e2e4"]
    plan = session.reset_board(dry_run=True)["transfers"]
    assert all("slot" in t["waypoints"][1] for t in plan if t["reset_phase"] == "clear_board")
    assert any(t["piece"] == "piece:e2" and t["reset_phase"] == "restore_initial" for t in plan)


def test_promoted_piece_uses_original_pawn_identity(tmp_path, monkeypatch):
    session = GameSession(cfg(tmp_path))
    monkeypatch.setattr("server_python.session_manager.GRAVEYARD_TOTAL_SLOTS", 36)
    monkeypatch.setattr(session, "_graveyard_xy", lambda slot: (10 + (slot % 12) * 17, 241 + (slot // 12) * 25))
    session.history = ["a2a4", "h7h5", "a4a5", "h5h4", "a5a6", "g7g6", "a6b7", "e7e6", "b7a8q"]
    for move in session.history:
        session.board.push_uci(move)
    session.graveyard_inventory[0] = {
        "piece_type": "pawn", "color": "black", "source_square": "b7",
        "move_uci": "a6b7", "source": "capture", "status": "placed",
    }
    session.graveyard_inventory[1] = {
        "piece_type": "rook", "color": "black", "source_square": "a8",
        "move_uci": "b7a8q", "source": "capture", "status": "placed",
    }
    session.graveyard_inventory[28] = {
        "piece_type": "pawn", "color": "white", "source_square": "b7",
        "move_uci": "b7a8q", "source": "promotion_pawn", "status": "placed",
        "replaced_piece": {"piece_type": "queen", "color": "white", "source": "initial_reserve", "status": "available"},
    }
    plan = session.reset_board(dry_run=True)["transfers"]
    assert any(t["piece"] == "piece:a2" and location(t["waypoints"][1]) == ("square", "a2") for t in plan)
    assert any(t["piece"] == "reserve:28" and location(t["waypoints"][1]) == ("slot", 28) for t in plan)


def test_preflight_failure_sends_no_gcode():
    printer = MarlinPrinter(Settings(actuator_type="static_fork"))
    sent = []
    printer.send_gcode = sent.append
    bad = {"type": "transfer", "waypoints": [
        {"x_mm": 100, "y_mm": 1, "approach_mm": 40, "approach_direction_y": -1},
        {"x_mm": 110, "y_mm": 100, "retreat_mm": 12, "retreat_direction_y": -1},
    ]}
    with pytest.raises(PrinterError):
        printer.reset_board_physically([bad])
    assert sent == []
