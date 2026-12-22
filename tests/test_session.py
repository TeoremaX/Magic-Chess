import json
import pytest
chess = pytest.importorskip("chess")
from types import SimpleNamespace
from server_python.session_manager import GameSession, SessionError
from server_python.config import Settings
from server_python.occupancy import occupied_squares
import server_python.session_manager as session_manager


def config(tmp_path):
    return SimpleNamespace(storage_file=str(tmp_path / "game.json"), board_id="a", game_id="test",
                           mode="local", board_color="white", allow_offboard=False,
                           printer_enabled=True, motion_calibrated=True,
                           cell_size_mm=27.43, effective_cell_size_x_mm=27.428571,
                           effective_cell_size_y_mm=26.857143,
                           board_origin_x_mm=-6.014286, board_origin_y_mm=1.571429,
                           graveyard_first_x_mm=7.7, graveyard_step_x_mm=18.0,
                           graveyard_columns=12, graveyard_rows=3,
                           graveyard_gap_y_mm=24.571429, graveyard_step_y_mm=25.0,
                           graveyard_row1_y_mm=241.0, graveyard_row2_y_mm=272.0,
                           graveyard_row3_y_mm=297.0,
                           graveyard_piece_radius_mm=7.7, graveyard_side="back",
                           board_border_x_mm=0.0, board_border_y_mm=0.0,
                           motion_x_min_mm=0.0, motion_x_max_mm=218.0,
                           motion_y_min_mm=0.0, motion_y_max_mm=300.0,
                           motion_z_min_mm=0.0, motion_z_max_mm=380.0,
                           board_surface_z_mm=0.0, board_z_delta_rank8_mm=-4.0,
                           graveyard_z_mm=7.5, z_grab_height=15.0,
                           effective_z_grab_height=15.0,
                           z_travel_safe=55.0, z_lift_after_pick_mm=40.0)


def sensor_message(squares, seq=0):
    return {"event_type": "occupancy", "board_id": "a", "boot_id": "boot", "sequence": seq,
            "occupied": list(squares)}


def test_local_confirmation_and_recovery(tmp_path):
    cfg = config(tmp_path); received = []
    s = GameSession(cfg, on_human_move=lambda u, e: received.append(u))
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))
    after = s.board.copy(); after.push_uci("e2e4")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    result = s.confirm_human()
    assert result["status"] == "accepted"
    assert s.history == ["e2e4"]
    assert received == ["e2e4"]
    restored = GameSession(cfg)
    assert restored.history == ["e2e4"]


def test_board_color_is_validated_and_persisted(tmp_path):
    cfg = config(tmp_path)
    session = GameSession(cfg)

    session.set_board_color("black")
    assert session.board_color == "black"
    assert GameSession(cfg).board_color == "black"

    with pytest.raises(ValueError):
        session.set_board_color("blue")
    assert session.board_color == "black"


def test_accept_external_passes_session_board_color(tmp_path, monkeypatch):
    cfg = config(tmp_path)
    session = GameSession(cfg, motor_publish=lambda command: None)
    session.set_board_color("black")
    session.receive_sensors(sensor_message(occupied_squares(session.board), 1))
    received = {}

    def fake_plan_actions(actions, occupied, **kwargs):
        received.update(kwargs)
        return [{"type": "transfer"}]

    monkeypatch.setattr(session_manager, "plan_actions", fake_plan_actions)
    session.accept_external("e2e4", "engine")

    assert received["board_color"] == "black"


def test_external_physical_completion(tmp_path):
    cfg=config(tmp_path); sent=[]
    s=GameSession(cfg, motor_publish=sent.append)
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))
    r=s.accept_external("e2e4", "engine")
    assert r["status"] == "scheduled" and len(sent)==1
    assert s.history==[]
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    assert s.history==[]
    after=s.board.copy();after.push_uci("e2e4")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert s.history==["e2e4"]


def test_vision_move_requires_matching_fens_and_camera_ack_after_motor(tmp_path):
    settings = Settings(
        board_id="a",
        mode="remote",
        board_color="white",
        remote_peer_id="peer",
        game_id="test",
        storage_file=str(tmp_path / "vision-game.json"),
        printer_enabled=True,
        motion_calibrated=True,
    )
    sent = []
    session = GameSession(settings, motor_publish=sent.append)
    session.board.push_uci("e2e4")
    session.history.append("e2e4")
    before_fen = session.board.fen()

    with pytest.raises(SessionError, match="positions do not match"):
        session.accept_external(
            "e7e5", "vision", vision_before_fen="not-the-current-fen"
        )
    assert sent == []

    result = session.accept_external("e7e5", "vision", vision_before_fen=before_fen)
    assert result["status"] == "scheduled"
    assert session.sensors is None

    expected_board = session.board.copy()
    expected_board.push_uci("e7e5")
    with pytest.raises(SessionError, match="has not completed"):
        session.confirm_vision_move("e7e5", expected_board.fen())

    session.receive_motor_status({
        "command_id": sent[0]["command_id"],
        "state": "completed",
    })
    assert session.history == ["e2e4"]
    with pytest.raises(SessionError, match="does not match"):
        session.confirm_vision_move("e7e5", session.board.fen())
    session.confirm_vision_move("e7e5", expected_board.fen())

    assert session.history == ["e2e4", "e7e5"]
    assert session.pending is None


@pytest.mark.parametrize(
    ("color", "setup_moves", "uci"),
    [
        ("white", (), "e2e4"),
        ("black", ("e2e4",), "e7e5"),
    ],
)
def test_voice_moves_use_printer_and_publish_after_physical_completion(
    tmp_path, color, setup_moves, uci
):
    cfg = config(tmp_path)
    cfg.mode = "remote"
    cfg.board_color = color
    sent = []
    published = []
    session = GameSession(
        cfg,
        motor_publish=sent.append,
        on_human_move=lambda move, event: published.append((move, event)),
    )
    for setup_move in setup_moves:
        session.board.push_uci(setup_move)
        session.history.append(setup_move)
    session.receive_sensors(sensor_message(occupied_squares(session.board), 1))

    result = session.accept_voice_move(uci)

    assert result["status"] == "scheduled"
    assert sent[0]["event_type"] == "motor_command"
    assert published == []
    session.receive_motor_status({
        "command_id": sent[0]["command_id"],
        "state": "completed",
    })
    after = session.board.copy()
    after.push_uci(uci)
    session.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert session.history[-1] == uci
    assert published[0][0] == uci


@pytest.mark.parametrize(
    ("color", "setup_moves", "uci"),
    [
        ("white", (), "e2e4"),
        ("black", ("e2e4",), "e7e5"),
    ],
)
def test_local_vision_moves_commit_and_publish_without_motor_commands(
    tmp_path, color, setup_moves, uci
):
    cfg = config(tmp_path)
    cfg.mode = "remote"
    cfg.board_color = color
    sent = []
    published = []
    session = GameSession(
        cfg,
        motor_publish=sent.append,
        on_human_move=lambda move, event: published.append((move, event)),
    )
    for setup_move in setup_moves:
        session.board.push_uci(setup_move)
        session.history.append(setup_move)

    result = session.accept_external(
        uci, "vision", vision_before_fen=session.board.fen()
    )

    assert result["status"] == "accepted"
    assert session.history[-1] == uci
    assert session.board.peek().uci() == uci
    assert sent == []
    assert published[0][0] == uci


def test_local_mode_vision_supports_both_colors_without_a_printer(tmp_path):
    cfg = config(tmp_path)
    cfg.printer_enabled = False
    cfg.motion_calibrated = False
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)

    for uci in ("e2e4", "e7e5"):
        result = session.accept_external(
            uci, "vision", vision_before_fen=session.board.fen()
        )
        assert result["status"] == "accepted"

    assert session.history == ["e2e4", "e7e5"]
    assert sent == []


@pytest.mark.parametrize("source", ["azure_remote", "engine", "bot", "lichess"])
def test_opponent_sources_always_schedule_physical_moves(tmp_path, source):
    cfg = config(tmp_path)
    cfg.mode = "remote"
    cfg.board_color = "black"
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)
    session.receive_sensors(sensor_message(occupied_squares(session.board), 1))

    result = session.accept_external("e2e4", source)

    assert result["status"] == "scheduled"
    assert len(sent) == 1
    assert sent[0]["event_type"] == "motor_command"


def test_remote_cannot_move_local_turn(tmp_path):
    cfg=config(tmp_path);cfg.mode="remote"
    s=GameSession(cfg)
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))
    from server_python.protocol import make_move_event
    event=make_move_event(s.board, chess.Move.from_uci("e2e4"), "remote")
    with pytest.raises(SessionError):s.accept_remote_event(event)


def test_explicit_homing_status(tmp_path):
    cfg=config(tmp_path); sent=[]
    s=GameSession(cfg, motor_publish=sent.append)
    result=s.start_homing()
    assert sent[0]["type"] == "home"
    assert result["command_id"] == sent[0]["command_id"]
    s.receive_motor_status({"command_id":sent[0]["command_id"],"state":"completed"})
    assert s.status()["homing"] == "completed"


def test_remote_promotion_waits_for_piece_change(tmp_path):
    cfg = config(tmp_path); sent=[]
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))
    s.accept_external("a7a8q", "engine")
    s.receive_motor_status({"command_id":sent[0]["command_id"],"state":"completed"})
    after=s.board.copy(); after.push_uci("a7a8q")
    s.receive_sensors(sensor_message(occupied_squares(after),2))
    assert s.history == []
    assert s.status()["pending"]["state"] == "awaiting_promotion_confirmation"
    s.confirm_promotion_swap()
    assert s.history == ["a7a8q"]


def test_external_promotion_uses_matching_reserved_piece(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.promotion_auto_enabled = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("a7a8q", "engine")

    assert sent[0]["action"] == "promotion_reserve"
    assert sent[0]["waypoints"][0]["graveyard_slot"] == 28
    assert s.capture_slot == 0
    assert s.promotion_reserve_used_slots == set()
    assert s.graveyard_inventory[28]["piece_type"] == "queen"
    assert s.graveyard_inventory[28]["status"] == "in_transit"
    assert s.graveyard_inventory[28]["pending_replacement"]["piece_type"] == "pawn"
    recovered = GameSession(cfg)
    assert recovered.capture_slot == 0
    assert recovered.promotion_reserve_used_slots == set()
    assert recovered.graveyard_inventory[28]["status"] == "needs_inspection"
    assert 28 in recovered.promotion_reserve_uncertain_slots
    assert "manual inspection required" in recovered.error
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    assert sent[-1]["action"] == "promotion_pawn"
    assert sent[-1]["waypoints"][-1]["slot"] == 28
    s.receive_motor_status({"command_id": sent[-1]["command_id"], "state": "completed"})

    after = s.board.copy()
    after.push_uci("a7a8q")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert s.history == ["a7a8q"]
    assert s.promotion_reserve_used_slots == set()
    assert s.capture_slot == 0
    assert s.graveyard_inventory[28]["piece_type"] == "pawn"
    assert s.graveyard_inventory[28]["status"] == "placed"


def test_captured_piece_identity_is_persisted_by_graveyard_slot(tmp_path):
    cfg = config(tmp_path)
    cfg.mode = "remote"
    cfg.board_color = "black"
    cfg.allow_offboard = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board()
    s.board.push_uci("e2e4")
    s.board.push_uci("d7d5")
    s.history = ["e2e4", "d7d5"]
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("e4d5", "azure_remote")

    assert sent[0]["action"] == "capture"
    assert sent[0]["waypoints"][-1]["x_mm"] == 7.7
    assert sent[0]["waypoints"][-1]["y_mm"] == 241.0
    assert s.graveyard_inventory[0] == {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "in_transit",
    }
    assert s.status()["graveyard_inventory"][0]["x_mm"] == 7.7
    assert s.status()["graveyard_inventory"][0]["y_mm"] == 241.0

    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    s.receive_motor_status({"command_id": sent[1]["command_id"], "state": "completed"})
    after = s.board.copy()
    after.push_uci("e4d5")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert s.graveyard_inventory[0]["status"] == "placed"
    with open(cfg.storage_file, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["graveyard_inventory"]["0"]["piece_type"] == "pawn"
    assert saved["graveyard_inventory"]["0"]["color"] == "black"
    assert saved["graveyard_inventory"]["0"]["status"] == "placed"
    restored = GameSession(cfg)
    assert restored.history == ["e2e4", "d7d5", "e4d5"]
    assert restored.graveyard_inventory[0]["piece_type"] == "pawn"
    assert restored.graveyard_inventory[0]["status"] == "placed"


def test_physical_reset_plan_returns_captured_pieces_without_printer(tmp_path):
    cfg = config(tmp_path)
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)
    session.board = chess.Board()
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

    with pytest.raises(SessionError, match="insufficient free physical slots"):
        session.reset_board()
    assert sent == []


def test_physical_reset_completion_restores_session_inventory(tmp_path):
    cfg = config(tmp_path)
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)
    assert session.reset_board()["status"] == "already_initial"

    assert session.history == []
    assert session.board == chess.Board()
    assert session.reset_state == "idle"
    assert session.sensors is None


def test_physical_reset_tracks_promoted_reserve_and_captured_pieces(tmp_path):
    cfg = config(tmp_path)
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)
    session.board = chess.Board()
    session.history = [
        "a2a4", "h7h5", "a4a5", "h5h4", "a5a6",
        "g7g6", "a6b7", "e7e6", "b7a8q",
    ]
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
        "replaced_piece": {
            "piece_type": "queen", "color": "white",
            "source": "initial_reserve", "status": "available",
        },
    }

    with pytest.raises(SessionError, match="insufficient free physical slots"):
        session.reset_board()
    assert sent == []


def test_checkmate_never_automatically_schedules_physical_reset(tmp_path):
    cfg = config(tmp_path)
    sent = []
    session = GameSession(cfg, motor_publish=sent.append)

    for move in ("f2f3", "e7e5", "g2g4", "d8h4"):
        before_fen = session.board.fen()
        session.accept_vision_move(move, before_fen)

    assert session.board.is_checkmate()
    assert not any(command.get("type") == "reset_board" for command in sent)
    assert session.reset_state == "idle"


def test_black_promotion_without_physical_reserve_requires_manual_swap(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.promotion_auto_enabled = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board("4k3/8/8/8/8/8/p7/4K3 b - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("a2a1q", "engine")

    assert sent[0]["action"] == "move"
    assert s.status()["pending"]["manual_promotion_required"] is True
    assert s.promotion_reserve_used_slots == set()
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    after = s.board.copy()
    after.push_uci("a2a1q")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert s.status()["pending"]["state"] == "awaiting_promotion_confirmation"
    s.confirm_promotion_swap()
    assert s.history == ["a2a1q"]


def test_captured_queen_can_be_reused_for_matching_promotion(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.promotion_auto_enabled = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.graveyard_inventory[0] = {
        "piece_type": "queen",
        "color": "white",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "placed",
    }
    s.board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("a7a8q", "engine")

    assert sent[0]["action"] == "promotion_reserve"
    assert sent[0]["waypoints"][0]["graveyard_slot"] == 0
    assert s.graveyard_inventory[0]["pending_replacement"]["piece_type"] == "pawn"
    recovered = GameSession(cfg)
    assert recovered.graveyard_inventory[0]["status"] == "needs_inspection"
    assert 0 in recovered.promotion_reserve_uncertain_slots
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    assert sent[1]["action"] == "promotion_pawn"
    s.receive_motor_status({"command_id": sent[1]["command_id"], "state": "completed"})
    after = s.board.copy()
    after.push_uci("a7a8q")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))

    assert s.graveyard_inventory[0]["piece_type"] == "pawn"
    assert s.graveyard_inventory[0]["source"] == "promotion_pawn"
    assert s.status()["promotion_reserve_remaining_by_color"]["white"]["queen"] == 2


def test_status_lists_reserve_piece_color_and_provisional_slot(tmp_path):
    s = GameSession(config(tmp_path))

    status = s.status()

    white_queen = next(
        reserve for reserve in status["promotion_reserves"]
        if reserve["slot"] == 28
    )
    second_white_queen = next(
        reserve for reserve in status["promotion_reserves"]
        if reserve["slot"] == 29
    )
    assert (white_queen["piece_type"], white_queen["color"], white_queen["status"]) == (
        "queen", "white", "available"
    )
    assert (second_white_queen["piece_type"], second_white_queen["color"], second_white_queen["status"]) == (
        "queen", "white", "available"
    )
    assert status["promotion_reserves"][-1]["slot"] == 30
    assert status["promotion_reserve_remaining_by_color"] == {
        "white": {"queen": 2, "rook": 1, "bishop": 0, "knight": 0},
        "black": {"queen": 0, "rook": 0, "bishop": 0, "knight": 0},
    }


def test_status_uses_configured_graveyard_geometry(tmp_path):
    cfg = config(tmp_path)
    cfg.cell_size_mm = 27.5
    cfg.effective_cell_size_x_mm = 27.5
    cfg.effective_cell_size_y_mm = 27.5
    cfg.board_origin_y_mm = 1.6
    cfg.board_border_x_mm = 15.0
    cfg.board_border_y_mm = 0.0
    cfg.graveyard_gap_y_mm = 7.7
    cfg.graveyard_step_y_mm = 24.0
    cfg.graveyard_row1_y_mm = 229.3
    cfg.graveyard_row2_y_mm = 253.3
    cfg.graveyard_row3_y_mm = 277.3
    s = GameSession(cfg)
    s.graveyard_inventory[0] = {
        "piece_type": "queen",
        "color": "white",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "available",
    }

    status = s.status()
    assert status["graveyard_inventory"][0]["y_mm"] == 229.3
    assert status["calibration_geometry"]["board_outer_bounds_mm"]["y_max"] == 221.6
    assert status["calibration_geometry"]["graveyard_last_center_mm"] == (169.7, 277.3)


def test_new_game_does_not_reuse_graveyard_slots_until_explicitly_cleared(tmp_path):
    cfg = config(tmp_path)
    s = GameSession(cfg)
    s.graveyard_inventory[0] = {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "a7",
        "move_uci": "a7a8q",
        "source": "capture",
        "status": "placed",
    }
    s.capture_slot = 1
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.reset_new_game()

    assert s.capture_slot == 1
    assert s.graveyard_inventory[0]["piece_type"] == "pawn"
    s.clear_graveyard_after_inspection()
    assert s.capture_slot == 0
    assert s.promotion_reserve_used_slots == set()
    assert len(s.graveyard_inventory) == 3


def test_legacy_graveyard_state_is_not_misread_as_promotion_stock(tmp_path):
    cfg = config(tmp_path)
    state = {
        "board_id": "a",
        "game_id": "test",
        "moves": [],
        "capture_slot": 17,
        "promotion_reserve_used_slots": [20],
        "board_color": "white",
        "mode": "local",
        "motion_in_flight": False,
    }
    with open(cfg.storage_file, "w", encoding="utf-8") as file:
        json.dump(state, file)

    s = GameSession(cfg)

    assert s.capture_slot == 17
    assert s.graveyard_untracked_slots == set(range(17)) | set(range(28, 36))
    assert 32 in s.promotion_reserve_uncertain_slots
    assert s.status()["capture_slots_remaining"] == 11
    assert "overlap promotion reserves" in s.error


def test_schema_three_reserves_migrate_to_last_row_without_losing_uncertainty(tmp_path):
    cfg = config(tmp_path)
    state = {
        "inventory_schema": 3,
        "board_id": "a",
        "game_id": "test",
        "moves": [],
        "capture_slot": 24,
        "graveyard_inventory": {
            str(slot): {
                "piece_type": "queen",
                "color": "white",
                "source": "initial_reserve",
                "status": "in_transit" if slot == 22 else "available",
            }
            for slot in range(16, 23)
        },
        "graveyard_untracked_slots": [23],
        "promotion_reserve_used_slots": [20],
        "promotion_reserve_uncertain_slots": [21],
        "promotion_reserve_in_transit_slots": [22],
        "board_color": "white",
        "mode": "local",
        "motion_in_flight": True,
    }
    with open(cfg.storage_file, "w", encoding="utf-8") as file:
        json.dump(state, file)

    session = GameSession(cfg)

    assert set(session.graveyard_inventory) == set(range(28, 35))
    assert session.graveyard_untracked_slots == {35}
    assert session.promotion_reserve_used_slots == {32}
    assert session.promotion_reserve_uncertain_slots == {33, 34}
    assert session.promotion_reserve_in_transit_slots == set()
    assert session.graveyard_inventory[34]["status"] == "needs_inspection"
    assert "manual inspection required" in session.error

    session.set_board_color("white")
    with open(cfg.storage_file, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["inventory_schema"] == 4
    assert set(saved["graveyard_inventory"]) == {str(slot) for slot in range(28, 35)}
