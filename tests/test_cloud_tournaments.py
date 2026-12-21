import json

import pytest

import cloud_server.main as cloud


class DummyMqtt:
    def publish(self, *args, **kwargs):
        return None


@pytest.fixture
def hub_factory(monkeypatch, tmp_path):
    monkeypatch.setattr(cloud, "STATE_FILE", tmp_path / "cloud_server_state.json")
    monkeypatch.setattr(cloud, "MQTT_USER", "")
    monkeypatch.setattr(cloud, "MQTT_TLS", False)
    monkeypatch.setattr(cloud.mqtt, "Client", lambda *args, **kwargs: DummyMqtt())

    hubs = []

    def create():
        hub = cloud.CloudHub()
        hub.mqtt = DummyMqtt()
        hub.bots.schedule_if_needed = lambda _game_id: None
        hubs.append(hub)
        return hub

    yield create
    for hub in hubs:
        hub.bots.shutdown()


def create_tournament(hub, tournament_format="knockout"):
    token, owner = hub.register_web_user("tourney_owner", "correct-horse-battery")
    tournament = hub.create_tournament("Test event", tournament_format, 180, owner["user_key"])
    return token, tournament


def add_players(hub, tournament_id, token, *participants):
    for participant in participants:
        hub.add_tournament_participant(tournament_id, participant, token)


def finish_by_resigning_white(hub, game_id):
    game = hub.games[game_id]
    hub.submit_move(game_id, game["white_board_id"], "e2e4")
    hub.submit_move(game_id, game["black_board_id"], "e7e5")
    hub.resign_game(game_id, game["white_board_id"])


def test_knockout_advances_winners_and_finishes_champion(hub_factory):
    hub = hub_factory()
    token, tournament = create_tournament(hub)
    add_players(hub, tournament["tournament_id"], token, "board_a", "board_b", "board_c", "board_d")

    started = hub.start_tournament_round(tournament["tournament_id"], token)
    assert len(started["rounds"][0]["matches"]) == 2
    assert all(match["game_id"] for match in started["rounds"][0]["matches"])
    assert all(hub.games[match["game_id"]]["time_control_sec"] == 180
               for match in started["rounds"][0]["matches"])

    for match in started["rounds"][0]["matches"]:
        finish_by_resigning_white(hub, match["game_id"])

    semifinals = hub.start_tournament_round(tournament["tournament_id"], token)
    assert [(match["white_id"], match["black_id"]) for match in semifinals["rounds"][1]["matches"]] == [
        ("board_b", "board_d")
    ]
    finish_by_resigning_white(hub, semifinals["rounds"][1]["matches"][0]["game_id"])

    final = hub.tournaments[tournament["tournament_id"]]
    assert final["status"] == "finished"
    assert final["winner_id"] == "board_d"


def test_round_robin_adds_bye_and_persists_tournament(hub_factory, tmp_path, monkeypatch):
    hub = hub_factory()
    token, tournament = create_tournament(hub, "rounds")
    add_players(hub, tournament["tournament_id"], token, "round_a", "round_b", "round_c")

    started = hub.start_tournament_round(tournament["tournament_id"], token)
    matches = started["rounds"][0]["matches"]
    assert len(matches) == 2
    assert sum(match["status"] == "bye" for match in matches) == 1
    active_match = next(match for match in matches if match["status"] == "active")
    finish_by_resigning_white(hub, active_match["game_id"])

    stored = json.loads((tmp_path / "cloud_server_state.json").read_text(encoding="utf-8"))
    assert stored["tournaments"][tournament["tournament_id"]]["rounds"][0]["status"] == "finished"
    assert active_match["game_id"] in stored["games"]

    reloaded = hub_factory()
    assert tournament["tournament_id"] in reloaded.tournaments
    assert reloaded.tournaments[tournament["tournament_id"]]["format"] == "rounds"


def test_clock_flag_finishes_tournament_game_and_sets_winner(hub_factory):
    hub = hub_factory()
    token, tournament = create_tournament(hub)
    add_players(hub, tournament["tournament_id"], token, "clock_a", "clock_b", "clock_c", "clock_d")
    started = hub.start_tournament_round(tournament["tournament_id"], token)
    match = started["rounds"][0]["matches"][0]
    game = hub.games[match["game_id"]]
    game["clock_started_at"] = 100.0
    game["white_time_left"] = 5.0

    assert hub._expire_clock_locked(game, now=105.0) is True
    assert game["status"] == "finished"
    assert game["result"] == "0-1"
    assert game["result_reason"] == "Tiempo agotado"
    assert hub.tournaments[tournament["tournament_id"]]["rounds"][0]["matches"][0]["winner_id"] == "clock_b"


def test_tournament_rejects_non_preset_time_control(hub_factory):
    hub = hub_factory()
    with pytest.raises(ValueError, match="Control de tiempo"):
        hub.create_tournament("Invalid", "rounds", 90, "web:owner")


def test_tournament_http_handlers_create_list_and_allow_self_join(hub_factory, monkeypatch):
    hub = hub_factory()
    monkeypatch.setattr(cloud, "hub", hub)
    token, owner = hub.register_web_user("http_owner", "correct-horse-battery")
    auth = f"Bearer {token}"

    created = cloud.post_tournament(
        cloud.TournamentCreateRequest(name="HTTP event", format="knockout", time_control_sec=300),
        auth,
    )
    joined = cloud.join_tournament(created["tournament_id"], None, auth)

    assert joined["participants"] == [owner["user_key"]]
    assert cloud.get_tournament(created["tournament_id"])["name"] == "HTTP event"
    assert cloud.list_tournaments()["tournaments"][0]["tournament_id"] == created["tournament_id"]
