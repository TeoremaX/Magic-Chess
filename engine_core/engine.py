"""Pure-Python baseline engine and experimental GRASP-inspired root diversification.

This is a learning/research baseline, not a competitive-strength engine.
Requires python-chess; can run unchanged on Raspberry Pi or optional PC.
"""
from __future__ import annotations
import random
import time
import chess

VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
          chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}


class SearchTimeout(Exception):
    pass


def evaluate(board: chess.Board) -> int:
    """Static evaluation from the SIDE TO MOVE's point of view."""
    score = 0
    for square, piece in board.piece_map().items():
        # Center control is a small tie-breaker, not a chess heuristic claim.
        file = chess.square_file(square); rank = chess.square_rank(square)
        center = int(6 - abs(3.5 - file) - abs(3.5 - rank))
        value = VALUES[piece.piece_type] + (center * 2 if piece.piece_type != chess.KING else 0)
        score += value if piece.color == board.turn else -value
    return score


def ordered(board: chess.Board) -> list[chess.Move]:
    return sorted(board.legal_moves,
                  key=lambda m: (board.is_capture(m),
                                 VALUES.get(board.piece_type_at(m.to_square), 0),
                                 bool(m.promotion)), reverse=True)


def negamax(board: chess.Board, depth: int, alpha: int, beta: int, deadline: float,
            nodes: list[int]) -> int:
    nodes[0] += 1
    if time.monotonic() >= deadline:
        raise SearchTimeout
    if board.is_checkmate():
        return -100000 - depth
    if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_draw():
        return 0
    if depth == 0:
        return evaluate(board)
    best = -10**9
    for move in ordered(board):
        board.push(move)
        try:
            score = -negamax(board, depth - 1, -beta, -alpha, deadline, nodes)
        finally:
            board.pop()
        best = max(best, score); alpha = max(alpha, score)
        if alpha >= beta:
            break
    return best


def choose_move(fen: str, max_time_ms: int = 1000, max_depth: int = 3,
                strategy: str = "alphabeta", seed: int = 7) -> tuple[str | None, dict]:
    """Iterative deepening with a legal fallback when the time budget expires."""
    board = chess.Board(fen)
    options = ordered(board)
    if not options:
        return None, {"nodes": 0, "depth": 0, "strategy": strategy}
    deadline = time.monotonic() + max(20, max_time_ms) / 1000
    result = options[0]; completed_depth = 0; nodes = [0]
    rnd = random.Random(seed)
    for depth in range(1, max(1, max_depth) + 1):
        try:
            scores = []
            for move in options:
                if time.monotonic() >= deadline:
                    raise SearchTimeout
                board.push(move)
                try:
                    score = -negamax(board, depth - 1, -10**9, 10**9, deadline, nodes)
                finally:
                    board.pop()
                scores.append((score, move))
            scores.sort(key=lambda row: row[0], reverse=True)
            if strategy == "grasp" and len(scores) > 1:
                # Experimental restricted candidate list over evaluated root moves.
                # Full GRASP/VND search will be an independent future research task.
                best, worst = scores[0][0], scores[-1][0]
                threshold = best - 0.15 * (best - worst)
                rcl = [move for value, move in scores if value >= threshold]
                result = rnd.choice(rcl)
            elif strategy == "alphabeta":
                result = scores[0][1]
            else:
                raise ValueError(f"Unsupported strategy: {strategy}")
            completed_depth = depth
            options = [move for _, move in scores]
        except SearchTimeout:
            break
    return result.uci(), {"nodes": nodes[0], "depth": completed_depth, "strategy": strategy}
