"""Chess MQTT JSON v2.0 as in docs/esquema_mqtt_v2.pdf.

Internal sensor/motor and remote coordination payloads are NOT v2.0 moves.
"""
from __future__ import annotations
from datetime import datetime, timezone
import chess

PROMOTIONS = {chess.QUEEN: "queen", chess.ROOK: "rook",
              chess.BISHOP: "bishop", chess.KNIGHT: "knight"}


def make_move_event(board: chess.Board, move: chess.Move, board_id: str, timestamp: int | None = None) -> dict:
    """Build the prescribed interop message using the PRE-MOVE position."""
    if move not in board.legal_moves:
        raise ValueError(f"Illegal move: {move.uci()}")
    moves = [{"from": chess.square_name(move.from_square),
              "to": chess.square_name(move.to_square)}]
    removals: list[dict] = []
    if board.is_en_passant(move):
        captured_square = move.to_square + (-8 if board.turn == chess.WHITE else 8)
        removals.append({"at": chess.square_name(captured_square)})
    elif board.is_capture(move):
        removals.append({"at": chess.square_name(move.to_square)})
    castling = board.is_castling(move)
    if castling:
        # Normal chess positions (not Chess960); king move is used in the document.
        rank = 0 if board.turn == chess.WHITE else 7
        kingside = chess.square_file(move.to_square) > chess.square_file(move.from_square)
        moves.append({"from": chess.square_name(chess.square(7 if kingside else 0, rank)),
                      "to": chess.square_name(chess.square(5 if kingside else 3, rank))})
    after = board.copy(stack=False)
    after.push(move)
    return {
        "event_type": "move",
        "timestamp": int(datetime.now(timezone.utc).timestamp()) if timestamp is None else timestamp,
        "board_id": board_id,
        "atomic_actions": {"moves": moves, "removals": removals},
        "game_context": {
            "is_castling": castling,
            "is_en_passant": board.is_en_passant(move),
            "promoted_to": PROMOTIONS.get(move.promotion),
            "is_check": after.is_check(),
            "is_mate": after.is_checkmate(),
        },
    }


def validate_move_event(message: dict) -> None:
    """Validate documented v2.0 fields; allow missing optional context in other clients."""
    if not isinstance(message, dict) or message.get("event_type") != "move":
        raise ValueError("Not a move event")
    actions = message.get("atomic_actions")
    if not isinstance(actions, dict) or not isinstance(actions.get("moves"), list) or not actions["moves"]:
        raise ValueError("Missing atomic_actions.moves")
    if not isinstance(actions.get("removals"), list):
        raise ValueError("Missing atomic_actions.removals")
    for pair in actions["moves"]:
        if not isinstance(pair, dict) or any(not isinstance(pair.get(x), str) or pair[x] not in chess.SQUARE_NAMES for x in ("from", "to")):
            raise ValueError("Invalid move squares")
    for item in actions["removals"]:
        if not isinstance(item, dict) or item.get("at") not in chess.SQUARE_NAMES:
            raise ValueError("Invalid removal square")
    if not isinstance(message.get("game_context", {}), dict):
        raise ValueError("Invalid game_context")


def event_to_uci(board: chess.Board, event: dict) -> chess.Move:
    """Match complete atomic actions; avoids trusting unverified external flags."""
    validate_move_event(event)
    for move in board.legal_moves:
        expected = make_move_event(board, move, event.get("board_id", ""), timestamp=0)
        if expected["atomic_actions"] == event["atomic_actions"]:
            context = event.get("game_context", {})
            # The PDF specifies queen as the default for basic promotion clients.
            promo = context.get("promoted_to", "queen" if move.promotion else None)
            if expected["game_context"]["promoted_to"] == promo:
                return move
    raise ValueError("No legal move matches the remote atomic actions and promotion")
