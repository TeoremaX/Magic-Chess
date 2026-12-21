import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import chess,chess.pgn
import app
from vision_state import Gate
from promotion import detect,snapshot
from azure_link import assignment
class TestIntegration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.t=10;self.seq=0
        self.fields=['PATH','board','mode','match','expected','fault','outbox','lichess_pending','switching','gate','revision','confirmation','confirmation_count','azure','azure_result','lichess_result','promotion','lichess_status']
        self.old={k:getattr(app,k) for k in self.fields}
        app.PATH=Path(self.temp.name)/'state.json';app.board=chess.Board();app.mode='azure'
        app.match={'board':app.BOARD_ID,'game':'','color':'random'};app.expected=None;app.fault='';app.outbox=None;app.lichess_pending=None
        app.switching=False;app.gate=Gate(lambda:self.t);app.revision=0;app.confirmation=None;app.confirmation_count=0;app.azure=type('FakeLink',(),{'online':True})();app.azure_result=None;app.lichess_result=None;app.promotion=None;app.lichess_status=''
    def tearDown(self):
        for k,v in self.old.items():setattr(app,k,v)
        self.temp.cleanup()
    def azure(self,moves,status='active',result=None):
        b=chess.Board()
        for u in moves:b.push_uci(u)
        app.azure_receive(app.azure,{'game_id':'game-123','white_board_id':app.BOARD_ID,'black_board_id':'srv_bot_medium','white_name':'Teo','black_name':'Bot','moves':moves,'fen':b.fen(),'status':status,'result':result})
    def observe(self,b,snap=None):
        self.seq+=1
        return app.observe(app.Observation(client_id='camera123',sequence=self.seq,pgn=str(chess.pgn.Game.from_board(b)),fen=b.fen(),active=True,revision=app.revision,frame=self.seq,snapshot=snapshot(b) if snap is None else snap))
    def stable(self,b,snap=None):
        self.observe(b,snap);self.t+=2.1;return self.observe(b,snap)
    def propose(self,uci):
        b=app.board.copy();b.push_uci(uci)
        rival=app.expected_required();s=self.stable(b)
        if rival:
            self.assertEqual(s['moves'][-1],uci);self.assertEqual(s['confirmation']['source'],'vision-rival')
        else:
            self.assertTrue(s['ready']);app.confirm()
    def test_complete_real_protocol_simulation(self):
        self.azure([]);self.assertEqual(app.match['game'],'game-123');self.assertEqual(app.match['color'],'white')
        self.propose('f2f3');self.assertEqual(app.history(app.board),[]);self.assertTrue(app.lichess_pending['topic'].endswith('/1'))
        self.azure([]);self.assertTrue(app.lichess_pending)
        self.azure(['f2f3','e7e5']);self.assertEqual(app.history(app.board),['f2f3']);self.assertEqual(app.expected,'e7e5')
        self.propose('e7e5');self.assertIsNone(app.lichess_pending)
        self.propose('g2g4');self.assertTrue(app.lichess_pending['topic'].endswith('/3'))
        self.azure(['f2f3','e7e5','g2g4','d8h4'],'finished','0-1')
        self.assertEqual(app.expected,'d8h4');self.assertIsNone(app.status()['outcome'])
        self.propose('d8h4');self.assertEqual(app.status()['outcome'],'0-1')
    def test_conflicting_server_history_blocks(self):
        self.azure([]);self.propose('e2e4');self.azure(['d2d4'])
        self.assertTrue(app.fault);self.assertFalse(app.can_confirm());self.assertEqual(app.history(app.board),[])
    def test_wrong_board(self):
        with self.assertRaises(ValueError):assignment({'game_id':'game-x','white_board_id':'x','black_board_id':'y'},'z')
    def test_underpromotion_rejects_wrong_physical_piece(self):
        app.mode='local';app.match={}
        for u in ['a2a4','h7h5','a4a5','h5h4','a5a6','h4h3','a6b7','h3g2']:app.board.push_uci(u)
        queen=app.board.copy();queen.push_uci('b7a8q')
        knight=app.board.copy();knight.push_uci('b7a8n')
        self.assertFalse(self.stable(queen)['ready'])
        app.choose_promotion('n',app.revision)
        self.assertFalse(self.stable(queen)['ready'])
        uncertain=snapshot(knight).replace('N','?',1)
        self.observe(knight,uncertain);self.assertEqual(app.promotion['selected'],'n')
        # Even if the speculative PGN contains queen, raw exact piece must be knight.
        self.assertTrue(self.stable(queen,snapshot(knight))['ready'])
        app.confirm();self.assertEqual(app.board.peek().uci(),'b7a8n')
    def test_four_promotion_pieces_and_pawn(self):
        b=chess.Board('8/P7/8/8/8/8/7k/K7 w - - 0 1')
        for piece in 'qrbn':
            after=b.copy();after.push_uci('a7a8'+piece)
            d=detect(b,snapshot(after));self.assertEqual(d['observed'],piece)
        after=b.copy();after.push_uci('a7a8q');raw=snapshot(after);raw=raw[:56]+'P'+raw[57:]
        self.assertIsNone(detect(b,raw)['observed'])

