"""Interoperability adapter. Moves are exact v2 JSON; sequence lives in topic.

A shared authenticated broker transports game messages. It is deliberately
separate from local actuator/sensor topics and credentials.
"""
from __future__ import annotations
from dataclasses import dataclass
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
    sequence: int = 0
    last_received: int = 0

    def subscriptions(self) -> list[tuple[str, int]]:
        return [(f"{prefix(self.game_id)}/moves/+/+", 1)]

    def send(self, event: dict) -> None:
        validate_move_event(event)
        self.sequence += 1
        topic = f"{prefix(self.game_id)}/moves/{self.board_id}/{self.sequence}"
        self.publish(topic, event, 1, False)

    def receive(self, topic: str, payload: dict) -> None:
        root = f"{prefix(self.game_id)}/moves/"
        if not topic.startswith(root):
            return
        tail = topic[len(root):].split("/")
        if len(tail) != 2 or not tail[1].isdigit() or tail[0] == self.board_id:
            return
        seq = int(tail[1])
        if seq <= self.last_received:
            return
        # Reject skips rather than silently losing a move; board sync required.
        if seq != self.last_received + 1:
            raise ValueError(f"Remote move gap: expected {self.last_received+1}, received {seq}")
        validate_move_event(payload)
        if payload.get("board_id") != tail[0]:
            raise ValueError("Remote board ID mismatch")
        self.inbound(payload)
        self.last_received = seq
