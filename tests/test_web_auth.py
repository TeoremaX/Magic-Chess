"""Check HTTP authentication and onboarding without exposing secrets."""
import pytest
pytest.importorskip("chess")
from fastapi import HTTPException
from server_python.web_app import HTML, create_app


class FakeSession:
    def status(self):
        return {"mode": "local", "sensor_connected": False}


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
