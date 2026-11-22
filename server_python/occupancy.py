"""Pure occupancy comparison: the ESP32 never guesses chess legality.

Snapshots cannot always disambiguate captures/promotions. Never invent a move.
"""
import chess


def occupied_squares(board: chess.Board) -> set[str]:
    return {chess.square_name(sq) for sq in chess.SQUARES if board.piece_at(sq)}


def candidate_moves(board: chess.Board, observed: set[str]) -> list[chess.Move]:
    if not all(square in chess.SQUARE_NAMES for square in observed):
        raise ValueError("Invalid sensor square name")
    possible = []
    for move in board.legal_moves:
        next_board = board.copy(stack=False)
        next_board.push(move)
        if occupied_squares(next_board) == observed:
            possible.append(move)
    return possible


def classify(board: chess.Board, observed: set[str]) -> dict:
    if observed == occupied_squares(board):
        return {"status": "synchronized", "candidates": []}
    options = candidate_moves(board, observed)
    return {"status": "candidate" if len(options) == 1 else "ambiguous" if options else "unrecognized",
            "candidates": [m.uci() for m in options]}
