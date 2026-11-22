import pytest
chess = pytest.importorskip("chess")
from engine_core.engine import choose_move


def test_baseline_legal_move():
    b = chess.Board()
    uci, meta = choose_move(b.fen(), max_time_ms=180, max_depth=2)
    assert chess.Move.from_uci(uci) in b.legal_moves
    assert meta["depth"] >= 0


def test_checkmate_no_move():
    board = chess.Board("7k/6Q1/5K2/8/8/8/8/8 b - - 0 1")
    uci, _ = choose_move(board.fen())
    assert uci is None


def test_grasp_root_legal():
    b = chess.Board()
    uci, _ = choose_move(b.fen(), max_time_ms=180, max_depth=2, strategy="grasp")
    assert chess.Move.from_uci(uci) in b.legal_moves
