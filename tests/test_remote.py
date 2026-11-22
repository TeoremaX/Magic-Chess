import pytest
pytest.importorskip("chess")
from server_python.remote_board_adapter import RemoteBoardAdapter
from server_python.protocol import make_move_event
import chess


def test_replay_and_gap():
    seen=[]; sent=[]
    a=RemoteBoardAdapter("A", "game", lambda *args: sent.append(args), seen.append, peer_id="B")
    e=make_move_event(chess.Board(), chess.Move.from_uci("e2e4"), "B")
    a.receive("magic/v2/games/game/moves/B/1", e)
    a.receive("magic/v2/games/game/moves/B/1", e)
    assert len(seen)==1
    with pytest.raises(ValueError): a.receive("magic/v2/games/game/moves/B/3", e)


def test_sequence_survives_restart(tmp_path):
    events=[]
    path=str(tmp_path / "remote.json")
    a=RemoteBoardAdapter("A", "g", lambda *args: events.append(args), lambda msg: None, peer_id="B", state_file=path)
    e=make_move_event(chess.Board(), chess.Move.from_uci("e2e4"), "A")
    a.send(e)
    b=RemoteBoardAdapter("A", "g", lambda *args: events.append(args), lambda msg: None, peer_id="B", state_file=path)
    assert b.sequence==1
    b.send(e)
    assert events[-1][0].endswith("/2")
