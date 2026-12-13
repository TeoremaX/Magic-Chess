"""Lichess Board API adapter (opt-in; never enables engine assistance in human play).

Uses NDJSON game/event streams and standard Board API endpoints. Live testing
requires an actual account, token with board:play, and eligible game.
"""
from __future__ import annotations

import json
import logging
from threading import Event, Thread
from typing import Callable, Optional

import requests

LOG = logging.getLogger(__name__)
BASE = "https://lichess.org"


class LichessAdapter:
    def __init__(
        self,
        token: str,
        game_id: Optional[str] = None,
        incoming: Optional[Callable[[list[str]], None]] = None,
        on_state: Optional[Callable[[dict], None]] = None,
    ) -> None:
        if not token:
            raise ValueError("A Lichess API token is required")
        if game_id is not None and not str(game_id).strip():
            raise ValueError("A Lichess game ID cannot be empty")

        self.game_id: Optional[str] = game_id
        self.incoming = incoming
        self.on_state = on_state
        self.your_color: Optional[str] = None
        self._username: Optional[str] = None

        self.http = requests.Session()
        self.writer = requests.Session()
        self.http.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/x-ndjson",
        })
        self.writer.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        })

        self.stopping = Event()
        self.seen_plies = 0

    def get_username(self) -> str:
        """Obtiene y cachea el usuario asociado al token (ej. 'joelmagic')."""
        if not self._username:
            res = self.writer.get(f"{BASE}/api/account", timeout=10)
            res.raise_for_status()
            self._username = str(res.json().get("id", "")).lower()
        return self._username

    def challenge_ai(
        self,
        level: int = 3,
        color: str = "white",
        clock_limit_sec: Optional[int] = None,
        clock_increment_sec: int = 0,
    ) -> str:
        """Crea partida contra el bot Stockfish de Lichess (niveles 1..8) y arranca el stream."""
        payload: dict[str, str | int] = {
            "level": max(1, min(8, int(level))),
            "color": color if color in ("white", "black", "random") else "white",
        }
        if clock_limit_sec and clock_limit_sec > 0:
            payload["clock.limit"] = int(clock_limit_sec)
            payload["clock.increment"] = max(0, int(clock_increment_sec))

        res = self.writer.post(f"{BASE}/api/challenge/ai", data=payload, timeout=15)
        res.raise_for_status()
        data = res.json()

        self.game_id = data["id"]
        self.seen_plies = 0
        if color in ("white", "black"):
            self.your_color = color
        self.start()
        return self.game_id

    def seek_online(
        self,
        time_min: int = 10,
        increment_sec: int = 0,
        color: str = "random",
        rated: bool = False,
    ) -> None:
        """Lanza búsqueda pública online (Rápida/Clásica) y engancha el stream al emparejar."""
        self.stopping.clear()
        self.seen_plies = 0

        # En la Board API los seeks públicos requieren ritmo Rápida o Clásica (>= 10 min)
        safe_time = max(10, int(time_min))
        seek_payload = {
            "time": safe_time,
            "increment": max(0, int(increment_sec)),
            "rated": "true" if rated else "false",
            "color": color if color in ("white", "black", "random") else "random",
        }

        def _hold_seek() -> None:
            try:
                # Lichess mantiene abierta esta petición mientras dura la búsqueda
                with self.writer.post(
                    f"{BASE}/api/board/seek",
                    data=seek_payload,
                    stream=True,
                    timeout=(10, 180),
                ) as resp:
                    resp.raise_for_status()
                    for _ in resp.iter_lines():
                        if self.stopping.is_set() or self.game_id:
                            break
            except requests.RequestException:
                if not self.stopping.is_set() and not self.game_id:
                    LOG.exception("Error manteniendo el seek online en Lichess")

        def _wait_game_start() -> None:
            try:
                with self.http.get(
                    f"{BASE}/api/stream/event",
                    stream=True,
                    timeout=(10, 180),
                ) as resp:
                    resp.raise_for_status()
                    for row in resp.iter_lines(decode_unicode=True):
                        if self.stopping.is_set():
                            return
                        if not row:
                            continue
                        ev = json.loads(row)
                        if ev.get("type") == "gameStart":
                            game_info = ev.get("game", {})
                            self.game_id = game_info.get("gameId") or game_info.get("id")
                            if self.game_id:
                                self.start()
                                return
            except (requests.RequestException, ValueError):
                if not self.stopping.is_set():
                    LOG.exception("Error escuchando evento gameStart de Lichess")

        Thread(target=_wait_game_start, name="lichess-event-stream", daemon=True).start()
        Thread(target=_hold_seek, name="lichess-seek", daemon=True).start()

    def start(self) -> None:
        if not self.game_id:
            raise ValueError("Cannot start game stream without a game_id")
        self.stopping.clear()
        Thread(target=self._listen, name="lichess-stream", daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()
        self.http.close()
        self.writer.close()

    def _resolve_color_from_game_full(self, event: dict) -> Optional[str]:
        white_info = event.get("white", {})
        black_info = event.get("black", {})
        if "aiLevel" in black_info and "aiLevel" not in white_info:
            return "white"
        if "aiLevel" in white_info and "aiLevel" not in black_info:
            return "black"
        try:
            me = self.get_username()
            if str(white_info.get("id", "")).lower() == me:
                return "white"
            if str(black_info.get("id", "")).lower() == me:
                return "black"
        except requests.RequestException:
            pass
        return self.your_color

    def _listen(self) -> None:
        while not self.stopping.is_set():
            try:
                url = f"{BASE}/api/board/game/stream/{self.game_id}"
                with self.http.get(url, stream=True, timeout=(10, 50)) as response:
                    response.raise_for_status()
                    for row in response.iter_lines(decode_unicode=True):
                        if self.stopping.is_set():
                            return
                        if not row:
                            continue
                        event = json.loads(row)
                        ev_type = event.get("type")
                        if ev_type == "gameFull":
                            self.your_color = self._resolve_color_from_game_full(event)
                            state = event.get("state", {})
                        elif ev_type == "gameState":
                            state = event
                        else:
                            continue

                        moves = state.get("moves", "").split()
                        if self.on_state:
                            self.on_state({
                                "type": ev_type,
                                "game_id": self.game_id,
                                "your_color": self.your_color,
                                "moves": moves,
                                "wtime": state.get("wtime"),
                                "btime": state.get("btime"),
                                "status": state.get("status", "started"),
                                "winner": state.get("winner"),
                            })

                        if len(moves) > self.seen_plies:
                            if self.incoming:
                                self.incoming(moves)
                            self.seen_plies = len(moves)

                self.stopping.wait(1.0)
            except (requests.RequestException, ValueError):
                LOG.exception("Lichess stream interrupted; retry after connectivity returns")
                self.stopping.wait(2.0)

    def submit_move(self, uci: str) -> None:
        if not self.game_id:
            raise RuntimeError("No active Lichess game_id")
        res = self.writer.post(
            f"{BASE}/api/board/game/{self.game_id}/move/{uci}",
            timeout=12,
            headers={"Accept": "application/json"},
        )
        res.raise_for_status()
        data = res.json()
        if not data.get("ok", False):
            raise RuntimeError(f"Lichess refused {uci}: {data}")

    def abort_or_resign(self) -> None:
        """Aborta si van <= 2 jugadas; si no, abandona la partida limpia en Lichess."""
        if not self.game_id:
            return
        abort_res = self.writer.post(f"{BASE}/api/board/game/{self.game_id}/abort", timeout=10)
        if abort_res.status_code >= 400:
            resign_res = self.writer.post(f"{BASE}/api/board/game/{self.game_id}/resign", timeout=10)
            resign_res.raise_for_status()