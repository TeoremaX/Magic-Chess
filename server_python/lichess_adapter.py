"""Lichess Board API adapter (opt-in; never enables engine assistance in human play).

Uses NDJSON game stream and standard Board API move endpoint. Live testing
requires an actual account, token with board:play, and eligible game.
"""
from __future__ import annotations
import json
import logging
from threading import Thread, Event
import requests

LOG = logging.getLogger(__name__)
BASE = "https://lichess.org"


class LichessAdapter:
    def __init__(self, token: str, game_id: str, incoming):
        if not token or not game_id:
            raise ValueError("A Lichess API token and game ID are required")
        self.game_id = game_id; self.incoming = incoming
        self.http = requests.Session()
        self.http.headers.update({"Authorization": f"Bearer {token}",
                                  "Accept": "application/x-ndjson"})
        self.running = Event()
        self.seen_plies = 0

    def start(self):
        self.running.set()
        Thread(target=self._listen, name="lichess-stream", daemon=True).start()

    def stop(self):
        self.running.clear()
        self.http.close()

    def _listen(self):
        while self.running.is_set():
            try:
                url = f"{BASE}/api/board/game/stream/{self.game_id}"
                with self.http.get(url, stream=True, timeout=(10, 50)) as response:
                    response.raise_for_status()
                    for row in response.iter_lines(decode_unicode=True):
                        if not self.running.is_set():
                            return
                        if not row:
                            continue
                        event = json.loads(row)
                        if event.get("type") == "gameFull":
                            state = event.get("state", {})
                        elif event.get("type") == "gameState":
                            state = event
                        else:
                            continue
                        moves = state.get("moves", "").split()
                        if len(moves) > self.seen_plies:
                            self.incoming(moves)
                            self.seen_plies = len(moves)
            except (requests.RequestException, ValueError):
                LOG.exception("Lichess stream interrupted; retry after connectivity returns")
                self.running.wait(0.5)  # Does not delay shutdown; best-effort retry.

    def submit_move(self, uci: str) -> None:
        res = self.http.post(f"{BASE}/api/board/game/{self.game_id}/move/{uci}",
                             timeout=12, headers={"Accept": "application/json"})
        res.raise_for_status()
        data = res.json()
        if not data.get("ok", False):
            raise RuntimeError(f"Lichess refused {uci}: {data}")
