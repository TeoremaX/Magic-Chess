"""Interoperability adapter. Moves are unmodified JSON v2.0, sequence in topic.

The shared broker must enforce topic ACLs and TLS. Durable counters avoid
replay after restart, but a full two-board handshake is future work.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import os
from pathlib import Path
from server_python.protocol import validate_move_event


def prefix(game_id: str) -> str:
    if not game_id or "/" in game_id or "+" in game_id or "#" in game_id:
        raise ValueError("Invalid game ID for MQTT topic")
    return f"magic/v2/games/{game_id}"


@dataclass
class RemoteBoardAdapter:
    board_id: str
    game_id: str
    publish: object
    inbound: object
    peer_id: str = ""
    state_file: str = ""
    sequence: int = 0
    last_received: int = 0

    def __post_init__(self):
        if not self.peer_id or self.peer_id == self.board_id or "/" in self.peer_id:
            raise ValueError("A distinct remote peer ID is required")
        if self.state_file:
            path = Path(self.state_file)
            if path.exists():
                info = json.loads(path.read_text(encoding="utf-8"))
                if info.get("game_id") != self.game_id or info.get("board_id") != self.board_id or info.get("peer_id") != self.peer_id:
                    raise ValueError("Existing remote sequence file belongs to another game")
                self.sequence = int(info["sequence"])
                self.last_received = int(info["last_received"])

    def _save(self):
        if not self.state_file:
            return
        path = Path(self.state_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps({"game_id": self.game_id, "board_id": self.board_id,
                                   "peer_id": self.peer_id, "sequence": self.sequence,
                                   "last_received": self.last_received}), encoding="utf-8")
        os.replace(tmp, path)

    def subscriptions(self) -> list[tuple[str, int]]:
        return [(f"{prefix(self.game_id)}/moves/{self.peer_id}/+", 1)]

    def send(self, event: dict) -> None:
        validate_move_event(event)
        if event.get("board_id") != self.board_id:
            raise ValueError("Outbound board ID mismatch")
        self.sequence += 1
        self._save()  # Reserve the sequence before publishing; never reuse after restart.
        topic = f"{prefix(self.game_id)}/moves/{self.board_id}/{self.sequence}"
        self.publish(topic, event, 1, False)

    def receive(self, topic: str, payload: dict) -> None:
        root = f"{prefix(self.game_id)}/moves/{self.peer_id}/"
        if not topic.startswith(root):
            return
        n = topic[len(root):]
        if not n.isdigit():
            return
        seq = int(n)
        if seq <= self.last_received:
            return
        if seq != self.last_received + 1:
            raise ValueError(f"Remote move gap: expected {self.last_received+1}, received {seq}")
        validate_move_event(payload)
        if payload.get("board_id") != self.peer_id:
            raise ValueError("Remote board ID mismatch")
        # Inbound must raise if the physical/session layer cannot accept it.
        self.inbound(payload)
        self.last_received = seq
        self._save()
