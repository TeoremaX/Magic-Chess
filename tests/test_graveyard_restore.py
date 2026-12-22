from types import SimpleNamespace

import pytest

from server_python.session_manager import GameSession, SessionError


def cfg(tmp_path, *, auto_restore_graveyard=False):
    return SimpleNamespace(
        storage_file=str(tmp_path / "game.json"),
        board_id="board_gy",
        game_id="test",
        mode="local",
        board_color="white",
        printer_enabled=True,
        motion_calibrated=True,
        auto_restore_graveyard=auto_restore_graveyard,
        cell_size_mm=27.43,
        effective_cell_size_x_mm=27.428571,
        effective_cell_size_y_mm=26.857143,
        board_origin_x_mm=-6.014286,
        board_origin_y_mm=1.571429,
        graveyard_first_x_mm=7.7,
        graveyard_step_x_mm=18.0,
        graveyard_columns=12,
        graveyard_rows=3,
        graveyard_gap_y_mm=24.571429,
        graveyard_step_y_mm=25.0,
        graveyard_row1_y_mm=241.0,
        graveyard_row2_y_mm=272.0,
        graveyard_row3_y_mm=297.0,
        graveyard_piece_radius_mm=7.7,
        graveyard_side="back",
        board_border_x_mm=0.0,
        board_border_y_mm=0.0,
        motion_x_min_mm=0.0,
        motion_x_max_mm=218.0,
        motion_y_min_mm=0.0,
        motion_y_max_mm=300.0,
        motion_z_min_mm=0.0,
        motion_z_max_mm=380.0,
        board_surface_z_mm=0.0,
        board_z_delta_rank8_mm=-4.0,
        graveyard_z_mm=9.0,
        z_grab_height=16.0,
        effective_z_grab_height=16.0,
        z_travel_safe=56.0,
        z_lift_after_pick_mm=40.0,
        fork_approach_mm=13.43,
        fork_release_retreat_y_mm=13.43,
    )


def test_restore_graveyard_returns_captured_piece_when_home_square_is_empty(tmp_path):
    published = []
    session = GameSession(cfg(tmp_path), motor_publish=published.append)
    # 1. e4 d5 2. exd5 Qxd5 (d5 occupied by Black Q, black d7 pawn captured on d5, d7 is EMPTY!)
    # 3. Nc3 Qxd2+? No, keep simple: 1. e4 d5 2. exd5 -> d7 is empty, d5 is occupied by white pawn
    for move in ("e2e4", "d7d5", "e4d5"):
        session.board.push_uci(move)
    session.history = ["e2e4", "d7d5", "e4d5"]
    session.graveyard_inventory[0] = {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "placed",
    }

    dry = session.restore_graveyard_pieces(dry_run=True)
    assert dry["count"] == 1
    assert dry["skipped"] == []
    assert dry["transfers"][0]["waypoints"][0]["slot"] == 0
    assert dry["transfers"][0]["waypoints"][1]["square"] == "d7"
    assert not published

    # Full reset still refuses safely because 31 slots < 35 pieces.
    with pytest.raises(SessionError, match="insufficient free physical slots"):
        session.reset_board(dry_run=True)

    # Execute graveyard restore and complete it.
    res = session.restore_graveyard_pieces()
    assert res["status"] == "scheduled"
    assert len(published) == 1
    assert published[0]["reset_scope"] == "graveyard"
    cid = published[0]["command_id"]
    session.receive_motor_status({"command_id": cid, "state": "completed"})
    assert 0 not in session.graveyard_inventory
    assert session.history == ["e2e4", "d7d5", "e4d5"]
    assert session.reset_state == "completed"


def test_restore_graveyard_skips_blocked_home_square(tmp_path):
    session = GameSession(cfg(tmp_path))
    # 1. e4 d5 2. exd5 Qd7 (black queen stands on d7, blocking black d7 pawn!)
    for move in ("e2e4", "d7d5", "e4d5", "d8d7"):
        session.board.push_uci(move)
    session.history = ["e2e4", "d7d5", "e4d5", "d8d7"]
    session.graveyard_inventory[0] = {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "placed",
    }
    dry = session.restore_graveyard_pieces(dry_run=True)
    assert dry["count"] == 0
    assert dry["skipped"] == [{
        "piece": "piece:d7",
        "slot": 0,
        "target_square": "d7",
        "reason": "target_occupied",
    }]


def test_restore_graveyard_handles_promotion_cascade(tmp_path):
    session = GameSession(cfg(tmp_path))
    history = ["a2a4", "h7h5", "a4a5", "h5h4", "a5a6", "g7g6", "a6b7", "e7e6", "b7a8q"]
    for move in history:
        session.board.push_uci(move)
    session.history = history
    session.graveyard_inventory[0] = {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "b7",
        "move_uci": "a6b7",
        "source": "capture",
        "status": "placed",
    }
    session.graveyard_inventory[1] = {
        "piece_type": "rook",
        "color": "black",
        "source_square": "a8",
        "move_uci": "b7a8q",
        "source": "capture",
        "status": "placed",
    }
    session.graveyard_inventory[28] = {
        "piece_type": "pawn",
        "color": "white",
        "source_square": "b7",
        "move_uci": "b7a8q",
        "source": "promotion_pawn",
        "status": "placed",
        "replaced_piece": {
            "piece_type": "queen",
            "color": "white",
            "source": "initial_reserve",
            "status": "available",
        },
    }
    dry = session.restore_graveyard_pieces(dry_run=True)
    pairs = [(t["piece"], t["reset_phase"]) for t in dry["transfers"]]
    assert ("piece:b7", "restore_from_graveyard") in pairs
    assert ("piece:a2", "restore_from_graveyard") in pairs
    assert ("reserve:28", "restore_reserve") in pairs
    assert ("piece:a8", "restore_from_graveyard") in pairs
    assert dry["skipped"] == []
