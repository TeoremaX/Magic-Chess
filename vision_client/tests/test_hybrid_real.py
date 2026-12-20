"""Integration with real python-chess, existing app and physical encoder handler.
Run with server/requirements.txt installed. No BLE or network required."""
import sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'server'))
try:
    import chess,chess.pgn
except ImportError:
    chess=None

@unittest.skipIf(chess is None,'Instala requirements.txt para la prueba de integracion')
class TestRealHybrid(unittest.TestCase):
    def setUp(self):
        import app
        from vision_state import Gate
        from hybrid_voice import HybridVoice
        from hardware_menu import Menu
        self.a=app;self.t=100;self.seq=0;self.events=0;self.menu=Menu();self.temp=tempfile.TemporaryDirectory()
        fields='PATH board mode match expected fault outbox lichess_pending switching gate revision confirmation confirmation_count promotion voice_controller local_result action_busy action_feedback seen_ids page'.split()
        self.old={k:getattr(app,k) for k in fields}
        from collections import deque
        app.PATH=Path(self.temp.name)/'state.json';app.board=chess.Board();app.mode='local';app.match={};app.expected=None
        app.fault='';app.outbox=None;app.lichess_pending=None;app.switching=False;app.gate=Gate(lambda:self.t)
        app.revision=0;app.confirmation=None;app.confirmation_count=0;app.promotion=None;app.local_result=None
        app.action_busy=False;app.action_feedback=None;app.seen_ids=deque(maxlen=256);app.page=0
        self.v=HybridVoice(app,lambda:self.t,'auto');app.voice_controller=self.v;self.v.set_link(True,'OK')
    def tearDown(self):
        for k,v in self.old.items():setattr(self.a,k,v)
        self.temp.cleanup()
    def observe(self,moves=(),delta=0):
        self.t+=delta;self.seq+=1;b=chess.Board()
        for u in moves:b.push_uci(u)
        return self.a.observe(self.a.Observation(client_id='camera123',sequence=self.seq,pgn=str(chess.pgn.Game.from_board(b)),
            fen=b.fen(),active=True,revision=self.a.revision,frame=self.seq,snapshot=self.a.piece_snapshot(b)))
    def stable(self,moves=()):
        self.observe(moves);return self.observe(moves,2)
    def press(self,repeat=False):
        from menu_app import handle
        if not repeat:self.events+=1
        handle(self.a,self.menu,dict(board_id=self.a.BOARD_ID,id=str(self.events),event_type='confirm',delta=0))
    def test_confirm_visual_priority(self):
        self.assertTrue(self.stable(['e2e4'])['ready'])
        self.press();self.press(repeat=True)
        self.assertEqual(self.a.history(self.a.board),['e2e4'])
        self.assertFalse(self.v.active)
    def test_encoder_dictate_authorize_commit_once(self):
        self.stable();self.press();self.press(repeat=True);self.assertEqual(self.v.phase,'prepare')
        for label in ('eco','dos','eco','cuatro'):
            for _ in range(3):self.observe(delta=1)
            ticket=self.v.claim();self.assertIsNotNone(ticket);self.v.capture_started(ticket,3)
            self.observe(delta=1);self.v.result(ticket,dict(kind=2,label=label,confidence=.99))
        self.press()
        self.assertEqual(self.v.phase,'physical')
        self.assertEqual(self.a.history(self.a.board),[])
        self.stable(['d2d4'])
        with self.assertRaises(ValueError):self.a.confirm()
        self.press()
        self.assertEqual(self.a.history(self.a.board),[])
        self.stable(['e2e4']);self.press();self.press(repeat=True)
        self.assertEqual(self.a.history(self.a.board),['e2e4'])
        self.assertFalse(self.v.active)
