from collections import deque
from pathlib import Path
import sys

import chess
from fastapi import HTTPException
import pytest

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import app as vision_app


def isolate_bridge_state(monkeypatch):
    monkeypatch.setattr(vision_app, "board", chess.Board())
    monkeypatch.setattr(vision_app, "mode", "local")
    monkeypatch.setattr(vision_app, "match", {})
    monkeypatch.setattr(vision_app, "expected", None)
    monkeypatch.setattr(vision_app, "switching", False)
    monkeypatch.setattr(vision_app, "action_busy", False)
    monkeypatch.setattr(vision_app, "fault", "")
    monkeypatch.setattr(vision_app, "outbox", None)
    monkeypatch.setattr(vision_app, "lichess_pending", None)
    monkeypatch.setattr(vision_app, "printer_bridge_expected", None)
    monkeypatch.setattr(vision_app, "printer_bridge_queue", deque())
    monkeypatch.setattr(
        vision_app,
        "printer_bridge_status",
        {"state": "disabled", "uci": None, "detail": None},
    )
    monkeypatch.setattr(vision_app, "save", lambda: None)
    monkeypatch.setenv("VISION_PRINTER_BRIDGE_URL", "http://printer.local")
    monkeypatch.setenv("VISION_PRINTER_BRIDGE_TOKEN", "test-token")


def test_bridge_queues_external_move_and_only_then_camera_confirmation(monkeypatch):
    isolate_bridge_state(monkeypatch)

    before_fen = vision_app.board.fen()
    vision_app.expect_external_move("e2e4")
    vision_app.push(chess.Move.from_uci("e2e4"))

    assert list(vision_app.printer_bridge_queue) == [
        {"action": "move", "uci": "e2e4", "before_fen": before_fen},
        {
            "action": "confirm",
            "uci": "e2e4",
            "after_fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        },
    ]
    assert vision_app.printer_bridge_expected is None


def test_local_camera_confirmed_move_does_not_start_printer_motion(monkeypatch):
    isolate_bridge_state(monkeypatch)

    before_fen = vision_app.board.fen()
    vision_app.push(chess.Move.from_uci("e2e4"))

    assert list(vision_app.printer_bridge_queue) == [
        {"action": "local_move", "uci": "e2e4", "before_fen": before_fen},
    ]
    assert all(item["action"] != "move" for item in vision_app.printer_bridge_queue)


def test_all_scope_still_does_not_repeat_a_camera_moved_local_piece(monkeypatch):
    isolate_bridge_state(monkeypatch)
    monkeypatch.setattr(vision_app, "PRINTER_MOVE_SCOPE", "all")

    before_fen = vision_app.board.fen()
    vision_app.push(chess.Move.from_uci("e2e4"))

    assert list(vision_app.printer_bridge_queue) == [
        {"action": "local_move", "uci": "e2e4", "before_fen": before_fen},
    ]
    assert all(item["action"] != "move" for item in vision_app.printer_bridge_queue)


def test_voice_move_scope_all_schedules_local_move_once_before_camera_ack(monkeypatch):
    isolate_bridge_state(monkeypatch)
    monkeypatch.setattr(vision_app, "PRINTER_MOVE_SCOPE", "all")

    before_fen = vision_app.board.fen()
    result = vision_app.submit_voice_move("e2e4")
    assert result["expected"] == "e2e4"
    assert vision_app.board.fen() == before_fen
    assert list(vision_app.printer_bridge_queue) == [
        {"action": "move", "uci": "e2e4", "before_fen": before_fen},
    ]

    vision_app.push(chess.Move.from_uci("e2e4"))
    assert list(vision_app.printer_bridge_queue)[-1]["action"] == "confirm"
    assert sum(item["action"] == "move" for item in vision_app.printer_bridge_queue) == 1


def test_voice_move_is_rejected_when_scope_or_bridge_is_disabled(monkeypatch):
    isolate_bridge_state(monkeypatch)
    with pytest.raises(HTTPException) as error:
        vision_app.submit_voice_move("e2e4")
    assert error.value.status_code == 409
    assert "MOVE_SCOPE=all" in error.value.detail

    monkeypatch.setattr(vision_app, "PRINTER_MOVE_SCOPE", "all")
    monkeypatch.delenv("VISION_PRINTER_BRIDGE_URL")
    with pytest.raises(HTTPException) as error:
        vision_app.submit_voice_move("e2e4")
    assert error.value.status_code == 409
    assert "desactivado" in error.value.detail
    assert not vision_app.printer_bridge_queue
