import sys, unittest, tempfile, os, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
try: import chess
except ImportError: chess=None
@unittest.skipIf(chess is None,'Instala requirements.txt para probar la sesion remota')
class TestRemote(unittest.TestCase):
    def setUp(self):
        import app
        self.a=app;self.tmp=tempfile.TemporaryDirectory();app.PATH=Path(self.tmp.name)/'state.json';app.board=chess.Board();app.mode='remote';app.match={'board':app.BOARD_ID,'peer':'board_02','game':'test','color':'white'};app.expected=None;app.outbox=None;app.fault='';app.lichess_pending=None;app.switching=False;app.gate.clear();app.remote=type('Link',(),{'subscribed':True})();self.t=100;app.gate.clock=lambda:self.t
    def tearDown(self): self.tmp.cleanup();self.a.remote=None
    def stable(self,uci):
        a=self.a;b=a.board.copy();b.push_uci(uci);raw=a.piece_snapshot(b)
        a.gate.observe('camera123',a.gate.last_sequence+1,uci,'test',frame=a.gate.last_sequence+1,snapshot=raw);self.t+=2;a.gate.observe('camera123',a.gate.last_sequence+1,uci,'test',frame=a.gate.last_sequence+1,snapshot=raw)
    def test_confirm_send_receive_no_echo(self):
        from interop import make_event,topic
        a=self.a;self.stable('e2e4');a.confirm();self.assertEqual(a.outbox['event']['atomic_actions']['moves'],[{'from':'e2','to':'e4'}]);a.outbox=None
        e=make_event(a.board,chess.Move.from_uci('e7e5'),'board_02');t=topic('test','board_02',1);a.remote_receive(t,json.dumps(e),False);self.assertEqual(a.expected,'e7e5');self.assertEqual(len(a.board.move_stack),1)
        self.stable('e7e5');a.maybe_rival();self.assertIsNone(a.outbox);self.assertEqual(len(a.board.move_stack),2);a.remote_receive(t,json.dumps(e),False);self.assertIsNone(a.expected);self.assertFalse(a.fault)
    def test_wait_for_remote(self):
        a=self.a;a.board.push_uci('e2e4');self.stable('e7e5')
        with self.assertRaises(ValueError): a.confirm()
    def test_gap(self):
        from interop import make_event,topic
        a=self.a;a.board.push_uci('e2e4');e=make_event(a.board,chess.Move.from_uci('e7e5'),'board_02');a.remote_receive(topic('test','board_02',2),json.dumps(e),False);self.assertTrue(a.fault);self.assertIsNone(a.expected)

