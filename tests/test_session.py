import pytest
chess = pytest.importorskip("chess")
from types import SimpleNamespace
from server_python.session_manager import GameSession, SessionError
from server_python.occupancy import occupied_squares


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
