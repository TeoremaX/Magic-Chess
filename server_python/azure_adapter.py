import json
import os
from typing import Callable, Optional
import paho.mqtt.client as mqtt

AZURE_HOST = os.getenv("AZURE_MQTT_HOST", "158.158.16.159")
AZURE_PORT = int(os.getenv("AZURE_MQTT_PORT", "1883"))
AZURE_USER = os.getenv("AZURE_MQTT_USER", "magicchess")
AZURE_PASS = os.getenv("AZURE_MQTT_PASS", "magic2026")


class AzureRemoteAdapter:
    """Cliente MQTT v2.0 para emparejamiento en Azure y sincronización entre tableros."""

    def __init__(
        self,
        board_id: str,
        on_match_start: Callable[[str, str, int], None],
        on_opponent_move: Callable[[str], None],
    ):
        self.board_id = board_id
        self.on_match_start = on_match_start      # callback(match_id, your_color, time_sec)
        self.on_opponent_move = on_opponent_move  # callback(uci_move)
        self.match_id: Optional[str] = None
        self.my_color: Optional[str] = None

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=board_id)
        self.client.username_pw_set(AZURE_USER, AZURE_PASS)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def connect(self) -> None:
        self.client.connect(AZURE_HOST, AZURE_PORT, keepalive=60)
        self.client.loop_start()

    def disconnect(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        client.subscribe(f"magicchess/board/{self.board_id}/match_start", qos=1)

    def find_match(self) -> None:
        """Envía solicitud de emparejamiento al árbitro de Azure."""
        self.match_id = None
        self.my_color = None
        payload = {
            "version": "2.0",
            "event": "find_match",
            "board_id": self.board_id,
        }
        self.client.publish("magicchess/lobby/join", json.dumps(payload), qos=1)

    def send_move(self, uci_move: str, fen: str = "") -> None:
        """Publica una jugada validada hacia el tablero rival en formato JSON v2.0."""
        if not self.match_id:
            return
        payload = {
            "version": "2.0",
            "event": "move",
            "match_id": self.match_id,
            "board_id": self.board_id,
            "color": self.my_color,
            "uci": uci_move,
            "fen": fen,
        }
        self.client.publish(f"magicchess/match/{self.match_id}/moves", json.dumps(payload), qos=1)

    def _on_message(self, client, userdata, msg) -> None:
        try:
            data = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            return

        event = data.get("event")

        if event == "match_assigned":
            if self.match_id is not None:
                return
            self.match_id = data["match_id"]
            self.my_color = data["your_color"]
            time_sec = int(data.get("time_control_sec", 300))
            client.subscribe(f"magicchess/match/{self.match_id}/moves", qos=1)
            self.on_match_start(self.match_id, self.my_color, time_sec)

        elif event == "move":
            # Ignorar el eco de nuestras propias jugadas
            if data.get("board_id") != self.board_id:
                self.on_opponent_move(data["uci"])