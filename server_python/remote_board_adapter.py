"""Interoperability adapter supporting JSON v2.0 and v2.1 match coordination.

Publishes hardware-agnostic moves (with match_id, seq, player_color, uci) and
handles game_start handshakes over chess/match/<match_id>/state and .../move.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import os
from pathlib import Path
import chess
from server_python.protocol import (
    validate_move_event,
    make_game_start_event,
    validate_game_start_event,
)

_PROMO_SUFFIX = {"queen": "q", "rook": "r", "bishop": "b", "knight": "n"}


def prefix(game_id: str) -> str:
    if not game_id or "/" in game_id or "+" in game_id or "#" in game_id:
        raise ValueError("Invalid game ID for MQTT topic")
    return f"magic/v2/games/{game_id}"


def match_prefix(match_id: str) -> str:
    if not match_id or "/" in match_id or "+" in match_id or "#" in match_id:
        raise ValueError("Invalid match ID for MQTT topic")
    return f"chess/match/{match_id}"


def _derive_uci(event: dict) -> str:
    if isinstance(event.get("uci"), str) and event["uci"]:
        return event["uci"]
    first = event["atomic_actions"]["moves"][0]
    uci = f"{first['from']}{first['to']}"
    promo = event.get("game_context", {}).get("promoted_to")
    if promo in _PROMO_SUFFIX:
        uci += _PROMO_SUFFIX[promo]
    return uci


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
    board_color: str = ""
    protocol_version: str = "2.0"
    on_game_start: object = None

    def __post_init__(self):
        if not self.peer_id or self.peer_id == self.board_id or "/" in self.peer_id:
            raise ValueError("A distinct remote peer ID is required")
        if self.board_color and self.board_color not in {"white", "black"}:
            raise ValueError("board_color must be white or black")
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
        subs = [(f"{prefix(self.game_id)}/moves/{self.peer_id}/+", 1)]
        if self.protocol_version == "2.1":
            m_root = match_prefix(self.game_id)
            subs.extend([
                (f"{m_root}/move", 1),
                (f"{m_root}/state", 1),
            ])
        return subs

    def publish_game_start(self, fen: str = chess.STARTING_FEN) -> dict:
        if not self.board_color:
            raise ValueError("board_color is required to publish game_start")
        event = make_game_start_event(self.game_id, self.board_id, self.board_color, fen=fen)
        self.publish(f"{match_prefix(self.game_id)}/state", event, 1, True)
        return event

    def send(self, event: dict) -> None:
        validate_move_event(event)
        if event.get("board_id") != self.board_id:
            raise ValueError("Outbound board ID mismatch")
        self.sequence += 1
        self._save()  # Reserve the sequence before publishing; never reuse after restart.

        outbound_event = dict(event)
        outbound_event["match_id"] = self.game_id
        outbound_event["seq"] = self.sequence
        outbound_event["uci"] = _derive_uci(event)
        if self.board_color:
            outbound_event["player_color"] = self.board_color

        legacy_topic = f"{prefix(self.game_id)}/moves/{self.board_id}/{self.sequence}"
        self.publish(legacy_topic, outbound_event, 1, False)

        if self.protocol_version == "2.1":
            v21_topic = f"{match_prefix(self.game_id)}/move"
            self.publish(v21_topic, outbound_event, 1, False)

    def _apply_inbound_move(self, seq: int, payload: dict) -> None:
        if seq <= self.last_received:
            return
        if seq != self.last_received + 1:
            raise ValueError(f"Remote move gap: expected {self.last_received + 1}, received {seq}")
        validate_move_event(payload)
        if payload.get("board_id") != self.peer_id:
            raise ValueError("Remote board ID mismatch")
        if payload.get("match_id") is not None and payload["match_id"] != self.game_id:
            raise ValueError("Remote match_id mismatch")
        if self.board_color and payload.get("player_color") == self.board_color:
            raise ValueError("Remote move claims local player color")
        self.inbound(payload)
        self.last_received = seq
        self._save()

    def receive(self, topic: str, payload: dict) -> None:
        legacy_root = f"{prefix(self.game_id)}/moves/{self.peer_id}/"
        m_root = match_prefix(self.game_id)

        if topic.startswith(legacy_root):
            n = topic[len(legacy_root):]
            if not n.isdigit():
                return
            self._apply_inbound_move(int(n), payload)
            return

        if topic == f"{m_root}/move":
            if not isinstance(payload, dict) or payload.get("board_id") == self.board_id:
                return  # Ignorar eco propio en topic compartido
            seq = payload.get("seq")
            if not isinstance(seq, int) or isinstance(seq, bool):
                raise ValueError("Missing integer seq in v2.1 move payload")
            self._apply_inbound_move(seq, payload)
            return

        if topic == f"{m_root}/state":
            if not isinstance(payload, dict) or payload.get("board_id") == self.board_id:
                return
            if payload.get("event_type") == "game_start":
                validate_game_start_event(payload)
                if payload["match_id"] != self.game_id:
                    raise ValueError("game_start match_id mismatch")
                if payload["board_id"] != self.peer_id:
                    raise ValueError("game_start board_id mismatch")
                if self.board_color and payload["player_color"] == self.board_color:
                    raise ValueError("Both boards configured with the same player_color")
                if callable(self.on_game_start):
                    self.on_game_start(payload)