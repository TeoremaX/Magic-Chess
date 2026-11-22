import pytest
chess = pytest.importorskip("chess")
from server_python.protocol import make_move_event, event_to_uci
from server_python.occupancy import candidate_moves, occupied_squares, classify


def test_basic_move():
    b = chess.Board(); m = chess.Move.from_uci("e2e4")
    e = make_move_event(b, m, "board_01", 1)
    assert e["atomic_actions"] == {"moves": [{"from": "e2", "to": "e4"}], "removals": []}
    assert event_to_uci(b, e) == m
    next_board = b.copy(); next_board.push(m)
    assert [x.uci() for x in candidate_moves(b, occupied_squares(next_board))] == ["e2e4"]


def test_castling():
    b = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    e = make_move_event(b, chess.Move.from_uci("e1g1"), "a")
    assert e["atomic_actions"]["moves"][1] == {"from": "h1", "to": "f1"}
    assert e["game_context"]["is_castling"] is True


def test_en_passant():
    b = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    e = make_move_event(b, chess.Move.from_uci("e5d6"), "a")
    assert e["atomic_actions"]["removals"] == [{"at": "d5"}]
    assert e["game_context"]["is_en_passant"] is True


def test_promotion_ambiguity():
    b = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    after = b.copy(); after.push_uci("a7a8q")
    result = classify(b, occupied_squares(after))
    assert result["status"] == "ambiguous" and len(result["candidates"]) == 4
    e = make_move_event(b, chess.Move.from_uci("a7a8n"), "a")
    assert e["game_context"]["promoted_to"] == "knight"
    assert event_to_uci(b, e).uci() == "a7a8n"


def test_illegal_move_rejected():
    b = chess.Board()
    with pytest.raises(ValueError): make_move_event(b, chess.Move.from_uci("e2e5"), "a")
