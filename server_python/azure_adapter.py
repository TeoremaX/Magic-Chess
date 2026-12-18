from __future__ import annotations
import json
import os
from pathlib import Path
import threading
import ssl
import time
from typing import Callable, Optional
import chess
import paho.mqtt.client as mqtt
import requests

AZURE_HOST = os.getenv("AZURE_MQTT_HOST", "158.158.16.159")
AZURE_PORT = int(os.getenv("AZURE_MQTT_PORT", "8883"))
AZURE_USER = os.getenv("AZURE_MQTT_USER", "magicchess")
AZURE_PASS = os.getenv("AZURE_MQTT_PASS", "magic2026")
AZURE_TLS  = os.getenv("AZURE_MQTT_TLS", "1").lower() in ("1", "true", "yes")
AZURE_CA   = os.getenv("AZURE_MQTT_CA", str(Path(__file__).resolve().parent.parent / "certs" / "ca.crt"))
AZURE_API_BASE_URL = os.getenv("AZURE_API_BASE_URL", "https://magicchess-joel.duckdns.org").rstrip("/")
PROFILE_FILE = Path(os.getenv("MAGIC_PROFILE_FILE", "magic_chess_profile.json"))


def load_player_name(default_board_id: str) -> str:
    env_name = os.getenv("MAGIC_PLAYER_NAME", "").strip()
    if PROFILE_FILE.exists():
        try:
            data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
            saved = (data.get("player_name") or "").strip()
            if saved:
                return saved
        except Exception:
            pass
    return env_name or default_board_id


def save_player_name(player_name: str) -> str:
    clean = player_name.strip()
    if not clean:
        raise ValueError("El nombre del jugador no puede estar vacío")
    PROFILE_FILE.write_text(json.dumps({"player_name": clean}, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


class AzureRemoteAdapter:
    """Cliente MQTT magic/v2 (TLS 8883) para auto-conexión al servidor central y emparejamiento automático."""

    def __init__(
        self,
        board_id: str,
        on_match_start: Callable[[str, str, int], None],
        on_opponent_move: Callable[[str], None],
        player_name: Optional[str] = None,
        on_game_over: Optional[Callable[[dict], None]] = None,
    ):
        self.board_id = board_id
        self.player_name = (player_name or "").strip() or load_player_name(board_id)
        self.on_match_start = on_match_start
        self.on_opponent_move = on_opponent_move
        self.on_game_over = on_game_over or (lambda _event: None)
        self._state_lock = threading.RLock()
        self.match_id: Optional[str] = None
        self.my_color: Optional[str] = None
        self.opponent_board_id: Optional[str] = None
        self.opponent_name: Optional[str] = None
        self.status: str = "offline"
        self.ply_count: int = 0

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"magic-{board_id}")
        if AZURE_USER:
            self.client.username_pw_set(AZURE_USER, AZURE_PASS)
        if AZURE_TLS:
            if AZURE_CA and os.path.exists(AZURE_CA):
                self.client.tls_set(ca_certs=AZURE_CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
            else:
                self.client.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLSv1_2)
                self.client.tls_insecure_set(True)

        will_payload = json.dumps({
            "event_type": "presence",
            "board_id": self.board_id,
            "player_name": self.player_name,
            "status": "offline",
        })
        self.client.will_set(f"magic/v2/lobby/presence/{self.board_id}", will_payload, qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def connect(self) -> None:
        self.client.connect_async(AZURE_HOST, AZURE_PORT, keepalive=60)
        self.client.loop_start()

    def disconnect(self) -> None:
        self.publish_presence("offline")
        self.client.loop_stop()
        self.client.disconnect()

    def set_player_name(self, name: str) -> str:
        self.player_name = save_player_name(name)
        self.publish_presence(self.status if self.status != "offline" else "online")
        return self.player_name

    def publish_presence(self, status: str = "online") -> None:
        with self._state_lock:
            self.status = status
        self._publish_presence(status)

    def _publish_presence(self, status: str) -> None:
        payload = {
            "event_type": "presence",
            "board_id": self.board_id,
            "player_name": self.player_name,
            "status": status,
            "timestamp": int(time.time()),
        }
        try:
            self.client.publish(f"magic/v2/lobby/presence/{self.board_id}", json.dumps(payload), qos=1, retain=True)
        except Exception:
            pass

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        if rc == 0:
            client.subscribe(f"magic/v2/board/{self.board_id}/match_start", qos=1)
            self.publish_presence("online")

    def _on_disconnect(self, client, userdata, flags, rc, properties=None) -> None:
        self.status = "offline"

    def find_match(self) -> None:
        """Envía solicitud de emparejamiento automático al servidor central."""
        with self._state_lock:
            if self.status == "searching":
                return
            self.match_id = None
            self.my_color = None
            self.opponent_board_id = None
            self.opponent_name = None
            self.ply_count = 0
            self.status = "searching"
        self._publish_presence("searching")
        payload = {
            "event_type": "find_match",
            "board_id": self.board_id,
            "player_name": self.player_name,
            "time_control_sec": 600,
        }
        self.client.publish("magic/v2/lobby/join", json.dumps(payload), qos=1)

    def cancel_search(self) -> dict:
        """Leave the cloud matchmaking queue; an assigned match wins any cancellation race."""
        with self._state_lock:
            if self.match_id is not None:
                return {"status": "already_matched", "game_id": self.match_id}
            if self.status != "searching":
                return {"status": "not_searching"}

        try:
            response = requests.post(
                f"{AZURE_API_BASE_URL}/api/lobby/leave",
                json={"board_id": self.board_id},
                timeout=5,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise RuntimeError("Azure matchmaking cancellation request failed") from exc

        if not isinstance(result, dict) or result.get("status") not in ("left", "not_in_queue"):
            raise RuntimeError("Azure matchmaking cancellation returned an unexpected response")

        with self._state_lock:
            if self.match_id is not None:
                return {"status": "already_matched", "game_id": self.match_id}
            if result["status"] == "left":
                self.status = "online"

        if result["status"] == "left":
            self._publish_presence("online")
        return result

    def resign_active_match(self) -> None:
        """Request resignation of this board from its active cloud match."""
        with self._state_lock:
            if not self.match_id or self.status != "in_game":
                raise RuntimeError("No active Azure match to resign")
            game_id = self.match_id
            self.status = "resigning"

        payload = json.dumps({"board_id": self.board_id})
        info = self.client.publish(
            f"magic/v2/games/{game_id}/resign", payload, qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            with self._state_lock:
                if self.match_id == game_id and self.status == "resigning":
                    self.status = "in_game"
            raise RuntimeError(f"Could not publish Azure resignation (rc={info.rc})")

    def send_move(self, uci_move: str, fen: str = "", event: Optional[dict] = None) -> None:
        """Publica una jugada validada en formato magic/v2 (atomic_actions + game_context)."""
        if not self.match_id:
            return
        self.ply_count += 1
        if event and "atomic_actions" in event:
            payload = dict(event)
            payload["game_id"] = self.match_id
            payload["board_id"] = self.board_id
            payload["uci"] = uci_move
            payload["fen"] = fen
        else:
            move = chess.Move.from_uci(uci_move)
            promo = chess.piece_symbol(move.promotion).lower() if move.promotion else None
            payload = {
                "event_type": "move",
                "timestamp": int(time.time()),
                "game_id": self.match_id,
                "board_id": self.board_id,
                "uci": uci_move,
                "fen": fen,
                "atomic_actions": {
                    "moves": [{"from": chess.square_name(move.from_square), "to": chess.square_name(move.to_square)}],
                    "removals": [],
                },
                "game_context": {
                    "is_castling": False,
                    "is_en_passant": False,
                    "promoted_to": promo,
                    "is_check": False,
                    "is_mate": False,
                },
            }
        self.client.publish(f"magic/v2/games/{self.match_id}/moves/{self.board_id}/{self.ply_count}", json.dumps(payload), qos=1)

    def _on_message(self, client, userdata, msg) -> None:
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except json.JSONDecodeError:
            return

        event = data.get("event_type") or data.get("event")

        if event == "match_assigned":
            with self._state_lock:
                if self.match_id is not None:
                    return
                self.match_id = data.get("game_id") or data.get("match_id")
                if not self.match_id:
                    return
                self.my_color = data["your_color"]
                self.opponent_board_id = data.get("opponent_board_id")
                self.opponent_name = data.get("opponent_name") or self.opponent_board_id or "Rival"
                self.status = "in_game"
                time_sec = int(data.get("time_control_sec", 600))
            client.subscribe(f"magic/v2/games/{self.match_id}/moves/+/+", qos=1)
            client.subscribe(f"magic/v2/games/{self.match_id}/events", qos=1)
            self.on_match_start(self.match_id, self.my_color, time_sec)

        elif event == "game_over":
            with self._state_lock:
                if not self.match_id or data.get("game_id") != self.match_id:
                    return
                self.status = "finished"
            self.on_game_over(data)

        elif event == "move":
            if data.get("board_id") == self.board_id:
                return
            uci = (data.get("uci") or "").strip().lower()
            if not uci:
                moves = (data.get("atomic_actions") or {}).get("moves") or []
                if moves:
                    uci = f"{moves[0]['from']}{moves[0]['to']}".lower()
                    promo = (data.get("game_context") or {}).get("promoted_to")
                    if promo:
                        uci += str(promo).lower()
            if uci:
                self.ply_count += 1
                self.on_opponent_move(uci)