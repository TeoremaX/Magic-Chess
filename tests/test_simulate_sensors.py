"""Safe simulator works from an official persisted chess position."""
import pytest
chess = pytest.importorskip("chess")
from types import SimpleNamespace
from scripts.simulate_sensors import board_from_storage, make_sensor_snapshot


def config(tmp_path):
    return SimpleNamespace(board_id="board_01", game_id="demo_game", storage_file=str(tmp_path / "state.json"))


def test_simulation_uses_official_history(tmp_path):
    cfg = config(tmp_path)
    cfg_file = tmp_path / "state.json"
    cfg_file.write_text('{"board_id":"board_01","game_id":"demo_game","moves":["e2e4"]}')
    board = board_from_storage(cfg)
    assert board.fullmove_number == 1 and not board.turn
    msg = make_sensor_snapshot(cfg, board)
    assert msg["event_type"] == "occupancy"
    assert "e4" in msg["occupied"] and "e2" not in msg["occupied"]
    assert len(msg["occupied"]) == 32


def test_simulator_refuses_incomplete_motion(tmp_path):
    cfg = config(tmp_path)
    (tmp_path / "state.json").write_text('{"board_id":"board_01","game_id":"demo_game","moves":[],"motion_in_flight":true}')
    with pytest.raises(RuntimeError, match="Incomplete physical motion"):
        board_from_storage(cfg)


def test_simulator_refuses_other_game(tmp_path):
    cfg = config(tmp_path)
    (tmp_path / "state.json").write_text('{"board_id":"board_02","game_id":"demo_game","moves":[]}')
    with pytest.raises(ValueError, match="another board"):
        board_from_storage(cfg)
