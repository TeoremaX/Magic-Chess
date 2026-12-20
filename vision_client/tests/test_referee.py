import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
try:
    import chess, chess.pgn
except ImportError:
    chess=None

@unittest.skipIf(chess is None,'Instala requirements.txt para probar el arbitro completo')
class TestReferee(unittest.TestCase):
    def setUp(self):
        import app
        from vision_state import Gate
        self.a=app; self.temp=tempfile.TemporaryDirectory(); self.t=100
        self.fields=['PATH','board','mode','match','expected','fault','outbox','lichess_pending','switching','gate','revision','confirmation','confirmation_count']
        self.old={k:getattr(app,k) for k in self.fields}
        app.PATH=Path(self.temp.name)/'state.json';app.board=chess.Board();app.mode='local';app.match={};app.expected=None;app.fault='';app.outbox=None;app.lichess_pending=None;app.switching=False;app.gate=Gate(lambda:self.t);app.revision=0;app.confirmation=None;app.confirmation_count=0;self.seq=0
    def tearDown(self):
        for k,v in self.old.items():setattr(self.a,k,v)
        self.temp.cleanup()
    def observe(self,moves,revision=None,snapshot=''):
        b=chess.Board()
        for m in moves:b.push_uci(m)
        self.seq+=1
        return self.a.observe(self.a.Observation(client_id='camera123',sequence=self.seq,pgn=str(chess.pgn.Game.from_board(b)),fen=b.fen(),active=True,revision=self.a.revision if revision is None else revision,frame=self.seq,snapshot=snapshot))
    def stable(self,moves):
        self.observe(moves);self.t+=2;return self.observe(moves)
    def test_confirmed_history_cannot_be_rewritten(self):
        self.assertTrue(self.stable(['e2e4'])['ready'])
        self.a.confirm_with_feedback('encoder')
        self.assertEqual(self.a.history(self.a.board),['e2e4'])
        s=self.observe(['d2d4'])
        self.assertFalse(s['ready']);self.assertIn('historial oficial',s['message'])
        self.assertEqual(s['moves'],['e2e4'])
        self.assertTrue(self.stable(['e2e4','e7e5'])['ready'])
        self.a.confirm_with_feedback('encoder')
        self.assertEqual(self.a.history(self.a.board),['e2e4','e7e5'])
    def test_old_revision_cannot_reopen_candidate(self):
        self.stable(['e2e4']);self.a.confirm_with_feedback('encoder')
        s=self.observe(['e2e4','e7e5'],revision=0)
        self.assertIsNone(s['candidate']);self.assertEqual(s['moves'],['e2e4'])
    def test_physical_contradiction_rejects_candidate(self):
        snapshot=self.a.piece_snapshot(self.a.board)
        self.observe(['e2e4'],snapshot=snapshot);self.t+=2
        s=self.observe(['e2e4'],snapshot=snapshot)
        self.assertFalse(s['ready']);self.assertTrue(s['vision_quality']['synchronized']);self.assertIsNone(s['candidate'])
    def test_early_button_reports_rejection(self):
        self.observe(['e2e4'])
        with self.assertRaises(ValueError):self.a.confirm_with_feedback('encoder')
        self.assertFalse(self.a.status()['confirmation']['ok']);self.assertEqual(self.a.status()['moves'],[])

    def test_exact_snapshot_recovers_speculative_tracker_without_commit(self):
        target=chess.Board();target.push_uci('e2e4')
        raw=self.a.piece_snapshot(target)
        s=self.observe(['d2d4'],snapshot=raw)
        self.assertEqual(s['candidate'],'e2e4');self.assertFalse(s['ready'])
        self.t+=2;s=self.observe(['d2d4'],snapshot=raw)
        self.assertTrue(s['ready']);self.assertEqual(s['moves'],[])
        self.a.confirm();self.assertEqual(self.a.history(self.a.board),['e2e4'])
