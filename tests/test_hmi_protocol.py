import json
from unittest.mock import MagicMock, patch

import paho.mqtt.client as mqtt
import pytest

from server_python.azure_adapter import AzureRemoteAdapter
from server_python.main import (
    abort_external_game,
    cancel_hmi_search,
    normalize_hmi_color,
    normalize_hmi_mode,
)
from server_python.session_manager import SessionError


@pytest.mark.parametrize(
    ("raw_mode", "expected"),
    [
        (0, "remote"),
        (1, "engine"),
        (2, "local"),
        (3, "demo"),
        ("offline_ai", "engine"),
        ("local_2p", "local"),
        ("lichess_online", "remote"),
    ],
)
def test_normalize_hmi_mode_accepts_legacy_and_firmware_values(raw_mode, expected):
    assert normalize_hmi_mode(raw_mode) == expected


@pytest.mark.parametrize("raw_mode", ["lichess_ai", "unknown", 4, True, None])
def test_normalize_hmi_mode_rejects_unsupported_values(raw_mode):
    with pytest.raises(ValueError, match="not supported|Unsupported"):
        normalize_hmi_mode(raw_mode)


@pytest.mark.parametrize(("raw_color", "expected"), [("white", "white"), ("black", "black")])
def test_normalize_hmi_color_preserves_explicit_color(raw_color, expected):
    assert normalize_hmi_color(raw_color) == expected


def test_normalize_hmi_color_random_chooses_a_side():
    with patch("server_python.main.random.choice", return_value="black") as choose:
        assert normalize_hmi_color("random") == "black"
    choose.assert_called_once_with(("white", "black"))


@pytest.mark.parametrize(("sub", "expected"), [(0, "white"), (1, "black")])
def test_normalize_hmi_color_keeps_legacy_sub_selector(sub, expected):
    assert normalize_hmi_color(None, legacy_sub=sub) == expected


def _make_azure_adapter():
    with patch("server_python.azure_adapter.mqtt.Client") as client_factory:
        adapter = AzureRemoteAdapter(
            "board_test", lambda *_: None, lambda *_: None, player_name="Test")
    return adapter, client_factory.return_value


def test_azure_cancel_search_uses_cloud_leave_endpoint():
    adapter, _ = _make_azure_adapter()
    adapter.status = "searching"
    response = MagicMock()
    response.json.return_value = {"status": "left", "queue_size": 0}

    with patch("server_python.azure_adapter.requests.post", return_value=response) as post:
        result = adapter.cancel_search()

    assert result["status"] == "left"
    post.assert_called_once_with(
        "https://magicchess-joel.duckdns.org/api/lobby/leave",
        json={"board_id": "board_test"},
        timeout=5,
    )
    assert adapter.status == "online"


def test_azure_cancel_search_does_not_cancel_an_assigned_match():
    adapter, _ = _make_azure_adapter()
    adapter.status = "in_game"
    adapter.match_id = "game-1"

    with patch("server_python.azure_adapter.requests.post") as post:
        result = adapter.cancel_search()

    assert result == {"status": "already_matched", "game_id": "game-1"}
    post.assert_not_called()


def test_azure_cancel_search_preserves_match_assigned_during_request():
    adapter, _ = _make_azure_adapter()
    adapter.status = "searching"
    response = MagicMock()
    response.json.return_value = {"status": "left", "queue_size": 0}

    def assign_match_during_request(*_args, **_kwargs):
        adapter.match_id = "game-race"
        adapter.status = "in_game"
        return response

    with patch(
        "server_python.azure_adapter.requests.post",
        side_effect=assign_match_during_request,
    ):
        result = adapter.cancel_search()

    assert result == {"status": "already_matched", "game_id": "game-race"}
    assert adapter.status == "in_game"


def test_hmi_cancel_search_reports_success_or_assignment_race():
    publish_ui = MagicMock()
    azure = MagicMock()
    azure.cancel_search.return_value = {"status": "left"}

    assert cancel_hmi_search(azure, publish_ui) is True
    publish_ui.assert_called_once_with({"event": "search_cancelled"})

    publish_ui.reset_mock()
    azure.cancel_search.return_value = {"status": "not_in_queue"}
    assert cancel_hmi_search(azure, publish_ui) is False
    assert publish_ui.call_args.args[0]["event"] == "search_cancel_failed"


def test_azure_resign_publishes_to_the_active_match():
    adapter, client = _make_azure_adapter()
    adapter.match_id = "game-1"
    adapter.status = "in_game"
    client.publish.return_value.rc = mqtt.MQTT_ERR_SUCCESS

    adapter.resign_active_match()

    topic, payload = client.publish.call_args.args[:2]
    assert topic == "magic/v2/games/game-1/resign"
    assert json.loads(payload) == {"board_id": "board_test"}
    assert client.publish.call_args.kwargs == {"qos": 1}
    assert adapter.status == "resigning"


def test_abort_external_game_routes_only_to_active_external_adapters():
    azure = MagicMock(match_id="game-1")
    lichess = MagicMock(game_id="lichess-game")

    assert abort_external_game("remote", azure, lichess) == "pending"
    azure.resign_active_match.assert_called_once_with()
    lichess.abort_or_resign.assert_not_called()

    assert abort_external_game("lichess", azure, lichess) == "complete"
    lichess.abort_or_resign.assert_called_once_with()


@pytest.mark.parametrize("mode", ["engine", "local", "remote", "demo"])
def test_abort_external_game_rejects_modes_without_an_active_external_match(mode):
    with pytest.raises(SessionError, match="active Azure or Lichess"):
        abort_external_game(mode, None, None)

