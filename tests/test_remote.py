import pytest
pytest.importorskip("chess")
from server_python.remote_board_adapter import RemoteBoardAdapter
from server_python.protocol import make_move_event
import chess


def test_replay_and_gap():
    seen=[]; sent=[]
    a=RemoteBoardAdapter("A", "game", lambda *args: sent.append(args), seen.append)
    e=make_move_event(chess.Board(), chess.Move.from_uci("e2e4"), "B")
    a.receive("magic/v2/games/game/moves/B/1", e)
    a.receive("magic/v2/games/game/moves/B/1", e)
    assert len(seen)==1
    with pytest.raises(ValueError): a.receive("magic/v2/games/game/moves/B/3", e)
