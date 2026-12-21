"""Check HTTP authentication and onboarding without exposing secrets."""
import pytest
pytest.importorskip("chess")
from fastapi import HTTPException
from server_python.web_app import (
    ClearGraveyardRequest,
    HTML,
    VisionMoveConfirmationRequest,
    VisionMoveRequest,
    VoiceMoveRequest,
    create_app,
)


class FakeSession:
    graveyard_cleared = False
    voice_move = None
    vision_move = None
    vision_confirmation = None

    def status(self):
        return {"mode": "local", "sensor_connected": False}

    def accept_external(self, uci, source, *, vision_before_fen):
        self.vision_move = (uci, source, vision_before_fen)
        return {"status": "scheduled"}

    def accept_voice_move(self, uci):
        self.voice_move = uci
        return {"status": "scheduled", "uci": uci}

    def accept_vision_move(self, uci, before_fen):
        self.vision_move = (uci, "vision", before_fen)
        return {"status": "accepted", "uci": uci}

    def confirm_vision_move(self, uci, after_fen):
        self.vision_confirmation = (uci, after_fen)

    def clear_graveyard_after_inspection(self):
        self.graveyard_cleared = True


def state_handler(app):
    return next(route.endpoint for route in app.routes if getattr(route, "path", None) == "/api/state")


def test_admin_token_is_required(monkeypatch):
    monkeypatch.setenv("MAGIC_ADMIN_TOKEN", "secret-value-for-test")
    state = state_handler(create_app(FakeSession()))
    for wrong in (None, "", "incorrect", "secret-value-for-tesT"):
        with pytest.raises(HTTPException) as error:
            state(x_magic_token=wrong)
        assert error.value.status_code == 401
    assert state(x_magic_token="secret-value-for-test")["mode"] == "local"


def test_blank_token_must_not_bypass_auth(monkeypatch):
    monkeypatch.delenv("MAGIC_ADMIN_TOKEN", raising=False)
    state = state_handler(create_app(FakeSession()))
    with pytest.raises(HTTPException) as error:
        state(x_magic_token="")
    assert error.value.status_code == 401


def test_ui_explains_required_token_without_initial_request():
    assert "Token de administrador (obligatorio)" in HTML
    assert "Introduce primero el token" in HTML
    assert "reload();</script>" not in HTML


def test_cemetery_clear_requires_admin_confirmation(monkeypatch):
    monkeypatch.setenv("MAGIC_ADMIN_TOKEN", "secret-value-for-test")
    session = FakeSession()
    clear = next(
        route.endpoint for route in create_app(session).routes
        if getattr(route, "path", None) == "/api/cemetery/clear"
    )

    with pytest.raises(HTTPException) as error:
        clear(req=ClearGraveyardRequest(confirm=False), x_magic_token="secret-value-for-test")
    assert error.value.status_code == 400
    assert not session.graveyard_cleared

    clear(req=ClearGraveyardRequest(confirm=True), x_magic_token="secret-value-for-test")
    assert session.graveyard_cleared


def test_vision_bridge_endpoints_require_admin_token_and_forward_fens(monkeypatch):
    monkeypatch.setenv("MAGIC_ADMIN_TOKEN", "secret-value-for-test")
    session = FakeSession()
    routes = create_app(session).routes
    move = next(route.endpoint for route in routes if getattr(route, "path", None) == "/api/vision/move")
    confirm = next(
        route.endpoint for route in routes
        if getattr(route, "path", None) == "/api/vision/confirm"
    )

    with pytest.raises(HTTPException) as error:
        move(req=VisionMoveRequest(uci="e2e4", before_fen="before"), x_magic_token=None)
    assert error.value.status_code == 401

    assert move(
        req=VisionMoveRequest(uci="e2e4", before_fen="before"),
        x_magic_token="secret-value-for-test",
    ) == {"status": "scheduled"}
    assert session.vision_move == ("e2e4", "vision_bridge", "before")
    local_move = next(
        route.endpoint for route in routes
        if getattr(route, "path", None) == "/api/vision/local_move"
    )
    assert local_move(
        req=VisionMoveRequest(uci="e2e4", before_fen="before"),
        x_magic_token="secret-value-for-test",
    ) == {"status": "accepted", "uci": "e2e4"}
    confirm(
        req=VisionMoveConfirmationRequest(uci="e2e4", after_fen="after"),
        x_magic_token="secret-value-for-test",
    )

    assert session.vision_move == ("e2e4", "vision", "before")
    assert session.vision_confirmation == ("e2e4", "after")


def test_voice_move_endpoint_requires_admin_token(monkeypatch):
    monkeypatch.setenv("MAGIC_ADMIN_TOKEN", "secret-value-for-test")
    session = FakeSession()
    voice_move = next(
        route.endpoint for route in create_app(session).routes
        if getattr(route, "path", None) == "/api/voice/move"
    )

    with pytest.raises(HTTPException) as error:
        voice_move(req=VoiceMoveRequest(uci="e2e4"), x_magic_token=None)
    assert error.value.status_code == 401
    assert voice_move(
        req=VoiceMoveRequest(uci="e2e4"),
        x_magic_token="secret-value-for-test",
    ) == {"status": "scheduled", "uci": "e2e4"}
    assert session.voice_move == "e2e4"
