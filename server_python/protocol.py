"""Chess MQTT JSON v2.0 / v2.1 interoperability payloads.

Hardware-agnostic move and match-coordination messages shared across boards.
"""
from __future__ import annotations
from datetime import datetime, timezone
import chess

PROMOTIONS = {chess.QUEEN: "queen", chess.ROOK: "rook",
              chess.BISHOP: "bishop", chess.KNIGHT: "knight"}
PROMOTION_TO_UCI = {v: k for k, v in PROMOTIONS.items()}


def make_move_event(board: chess.Board, move: chess.Move, board_id: str,
                    timestamp: int | None = None, *,
                    match_id: str | None = None,
                    seq: int | None = None,
                    player_color: str | None = None,
                    include_uci: bool = False) -> dict:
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
        rank = 0 if board.turn == chess.WHITE else 7
        kingside = chess.square_file(move.to_square) > chess.square_file(move.from_square)
        moves.append({"from": chess.square_name(chess.square(7 if kingside else 0, rank)),
                      "to": chess.square_name(chess.square(5 if kingside else 3, rank))})
    after = board.copy(stack=False)
    after.push(move)
    payload: dict = {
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
    if include_uci:
        payload["uci"] = move.uci()
    if match_id is not None:
        payload["match_id"] = match_id
    if seq is not None:
        payload["seq"] = seq
    if player_color is not None:
        payload["player_color"] = player_color
    return payload


def validate_move_event(message: dict) -> None:
    """Validate v2.0 and optional v2.1 fields; allow missing optional context in basic clients."""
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

    # Validación opcional de campos v2.1
    if message.get("match_id") is not None:
        if not isinstance(message["match_id"], str) or not message["match_id"].strip():
            raise ValueError("Invalid match_id")
    if message.get("seq") is not None:
        if not isinstance(message["seq"], int) or isinstance(message["seq"], bool) or message["seq"] < 1:
            raise ValueError("Invalid sequence number")
    if message.get("player_color") is not None:
        if message["player_color"] not in {"white", "black"}:
            raise ValueError("Invalid player_color")
    if message.get("uci") is not None:
        if not isinstance(message["uci"], str):
            raise ValueError("Invalid uci field")
        try:
            chess.Move.from_uci(message["uci"])
        except ValueError as exc:
            raise ValueError("Malformed uci move") from exc


def event_to_uci(board: chess.Board, event: dict) -> chess.Move:
    """Match complete atomic actions; verifies optional uci if present."""
    validate_move_event(event)
    declared_uci = event.get("uci")
    for move in board.legal_moves:
        expected = make_move_event(board, move, event.get("board_id", ""), timestamp=0)
        if expected["atomic_actions"] == event["atomic_actions"]:
            context = event.get("game_context", {})
            promo = context.get("promoted_to", "queen" if move.promotion else None)
            if expected["game_context"]["promoted_to"] == promo:
                if declared_uci is not None and move.uci() != declared_uci:
                    raise ValueError("Declared uci does not match atomic_actions")
                return move
    raise ValueError("No legal move matches the remote atomic actions and promotion")


def make_game_start_event(match_id: str, board_id: str, player_color: str,
                          fen: str = chess.STARTING_FEN,
                          timestamp: int | None = None) -> dict:
    """Build v2.1 match handshake / start event for chess/match/<match_id>/state."""
    if not match_id or not board_id:
        raise ValueError("match_id and board_id are required")
    if player_color not in {"white", "black"}:
        raise ValueError("player_color must be white or black")
    chess.Board(fen)  # Valida que el FEN inicial sea correcto
    return {
        "event_type": "game_start",
        "protocol_version": "2.1",
        "timestamp": int(datetime.now(timezone.utc).timestamp()) if timestamp is None else timestamp,
        "match_id": match_id,
        "board_id": board_id,
        "player_color": player_color,
        "fen": fen,
    }


def validate_game_start_event(message: dict) -> None:
    """Validate v2.1 game_start handshake payload."""
    if not isinstance(message, dict) or message.get("event_type") != "game_start":
        raise ValueError("Not a game_start event")
    if not isinstance(message.get("match_id"), str) or not message["match_id"].strip():
        raise ValueError("Missing match_id")
    if not isinstance(message.get("board_id"), str) or not message["board_id"].strip():
        raise ValueError("Missing board_id")
    if message.get("player_color") not in {"white", "black"}:
        raise ValueError("Invalid player_color in game_start")
    if "fen" in message:
        if not isinstance(message["fen"], str):
            raise ValueError("Invalid fen in game_start")
        try:
            chess.Board(message["fen"])
        except ValueError as exc:
            raise ValueError("Malformed fen in game_start") from exc