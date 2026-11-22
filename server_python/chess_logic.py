"""Chess-specific operations: legal move recovery and interoperability encoding.

All chess semantics stay on the Raspberry/PC, never on the ESP32.
"""
from __future__ import annotations
import chess
from server_python.occupancy import candidate_moves
from server_python.protocol import make_move_event, event_to_uci


def resolve_occupancy(board: chess.Board, occupied: set[str], uci: str | None = None) -> tuple[chess.Move | None, list[str]]:
    """Recover from before/after occupancy; expose ambiguity instead of guessing."""
    choices = candidate_moves(board, occupied)
    if uci:
        selected = [m for m in choices if m.uci() == uci]
        return (selected[0], []) if len(selected) == 1 else (None, [m.uci() for m in choices])
    return (choices[0], []) if len(choices) == 1 else (None, [m.uci() for m in choices])


def encode_move(board: chess.Board, move: chess.Move, board_id: str) -> dict:
    return make_move_event(board, move, board_id)


def decode_move(board: chess.Board, event: dict) -> chess.Move:
    return event_to_uci(board, event)
