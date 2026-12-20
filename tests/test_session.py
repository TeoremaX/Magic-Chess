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
                           mode="local", board_color="white", allow_offboard=False)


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
        game_id="test",
        storage_file=str(tmp_path / "vision-game.json"),
        printer_enabled=True,
        motion_calibrated=True,
    )
    sent = []
    session = GameSession(settings, motor_publish=sent.append)
    before_fen = session.board.fen()

    with pytest.raises(SessionError, match="positions do not match"):
        session.accept_external(
            "e2e4", "vision", vision_before_fen="not-the-current-fen"
        )
    assert sent == []

    result = session.accept_external("e2e4", "vision", vision_before_fen=before_fen)
    assert result["status"] == "scheduled"
    assert session.sensors is None

    expected_board = session.board.copy()
    expected_board.push_uci("e2e4")
    with pytest.raises(SessionError, match="has not completed"):
        session.confirm_vision_move("e2e4", expected_board.fen())

    session.receive_motor_status({
        "command_id": sent[0]["command_id"],
        "state": "completed",
    })
    assert session.history == []
    with pytest.raises(SessionError, match="does not match"):
        session.confirm_vision_move("e2e4", session.board.fen())
    session.confirm_vision_move("e2e4", expected_board.fen())

    assert session.history == ["e2e4"]
    assert session.pending is None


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
    cfg.cell_size_mm = 27.5
    cfg.board_origin_x_mm = -1.0
    cfg.board_origin_y_mm = 18.75
    cfg.promotion_auto_enabled = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("a7a8q", "engine")

    assert sent[0]["action"] == "promotion_reserve"
    assert sent[0]["waypoints"][0]["graveyard_slot"] == 16
    assert s.capture_slot == 0
    assert s.promotion_reserve_used_slots == set()
    assert s.graveyard_inventory[16]["piece_type"] == "queen"
    assert s.graveyard_inventory[16]["status"] == "in_transit"
    assert s.graveyard_inventory[16]["pending_replacement"]["piece_type"] == "pawn"
    recovered = GameSession(cfg)
    assert recovered.capture_slot == 0
    assert recovered.promotion_reserve_used_slots == set()
    assert recovered.graveyard_inventory[16]["status"] == "needs_inspection"
    assert 16 in recovered.promotion_reserve_uncertain_slots
    assert "manual inspection required" in recovered.error
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    assert sent[-1]["action"] == "promotion_pawn"
    assert sent[-1]["waypoints"][-1]["slot"] == 16
    s.receive_motor_status({"command_id": sent[-1]["command_id"], "state": "completed"})

    after = s.board.copy()
    after.push_uci("a7a8q")
    s.receive_sensors(sensor_message(occupied_squares(after), 2))
    assert s.history == ["a7a8q"]
    assert s.promotion_reserve_used_slots == set()
    assert s.capture_slot == 0
    assert s.graveyard_inventory[16]["piece_type"] == "pawn"
    assert s.graveyard_inventory[16]["status"] == "placed"


def test_captured_piece_identity_is_persisted_by_graveyard_slot(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.cell_size_mm = 27.5
    cfg.board_origin_x_mm = -1.0
    cfg.board_origin_y_mm = 18.75
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board()
    s.board.push_uci("e2e4")
    s.board.push_uci("d7d5")
    s.history = ["e2e4", "d7d5"]
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("e4d5", "engine")

    assert s.graveyard_inventory[0] == {
        "piece_type": "pawn",
        "color": "black",
        "source_square": "d5",
        "move_uci": "e4d5",
        "source": "capture",
        "status": "in_transit",
    }
    assert s.status()["graveyard_inventory"][0]["x_mm"] == 10.0
    assert s.status()["graveyard_inventory"][0]["y_mm"] == 252.5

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


def test_black_promotion_uses_black_reserve_slot(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.cell_size_mm = 27.5
    cfg.board_origin_x_mm = -1.0
    cfg.board_origin_y_mm = 18.75
    cfg.promotion_auto_enabled = True
    sent = []
    s = GameSession(cfg, motor_publish=sent.append)
    s.board = chess.Board("4k3/8/8/8/8/8/p7/4K3 b - - 0 1")
    s.receive_sensors(sensor_message(occupied_squares(s.board), 1))

    s.accept_external("a2a1q", "engine")

    assert sent[0]["action"] == "promotion_reserve"
    s.receive_motor_status({"command_id": sent[0]["command_id"], "state": "completed"})
    assert sent[1]["action"] == "promotion_pawn"
    assert sent[0]["waypoints"][0]["graveyard_slot"] == 20
    assert s.graveyard_inventory[20]["color"] == "black"
    assert s.promotion_reserve_used_slots == set()


def test_captured_queen_can_be_reused_for_matching_promotion(tmp_path):
    cfg = config(tmp_path)
    cfg.allow_offboard = True
    cfg.cell_size_mm = 27.5
    cfg.board_origin_x_mm = -1.0
    cfg.board_origin_y_mm = 18.75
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
        if reserve["slot"] == 16
    )
    black_queen = next(
        reserve for reserve in status["promotion_reserves"]
        if reserve["slot"] == 20
    )
    assert (white_queen["piece_type"], white_queen["color"], white_queen["status"]) == (
        "queen", "white", "available"
    )
    assert (black_queen["piece_type"], black_queen["color"], black_queen["status"]) == (
        "queen", "black", "available"
    )
    assert status["promotion_reserve_remaining_by_color"] == {
        "white": {"queen": 2, "rook": 1, "bishop": 0, "knight": 1},
        "black": {"queen": 2, "rook": 1, "bishop": 0, "knight": 1},
    }


def test_status_uses_configured_graveyard_geometry(tmp_path):
    cfg = config(tmp_path)
    cfg.cell_size_mm = 27.5
    cfg.board_origin_y_mm = 20.0
    cfg.board_border_x_mm = 15.0
    cfg.board_border_y_mm = 15.0
    cfg.graveyard_gap_y_mm = 10.0
    cfg.graveyard_step_y_mm = 18.0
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
    assert status["graveyard_inventory"][0]["y_mm"] == 265.0
    assert status["calibration_geometry"]["board_outer_bounds_mm"]["y_max"] == 255.0
    assert status["calibration_geometry"]["graveyard_last_center_mm"] == (208.0, 283.0)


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
    assert len(s.graveyard_inventory) == 8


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

    assert s.capture_slot == 24
    assert s.graveyard_untracked_slots == set(range(24))
    assert 20 in s.promotion_reserve_uncertain_slots
    assert s.status()["capture_slots_remaining"] == 0
    assert "overlap promotion reserves" in s.error
