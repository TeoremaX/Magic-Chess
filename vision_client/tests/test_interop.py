import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
try:
    import chess
except ImportError:
    chess=None
@unittest.skipIf(chess is None,'Instala requirements.txt para probar el protocolo')
class TestInterop(unittest.TestCase):
    def roundtrip(self,fen,uci):
        from interop import make_event,decode
        b=chess.Board(fen); m=chess.Move.from_uci(uci); e=make_event(b,m,'board_02')
        self.assertEqual(decode(b,e,'board_02'),m);return e
    def test_move(self): self.assertEqual(self.roundtrip(chess.STARTING_FEN,'e2e4')['atomic_actions']['moves'],[{'from':'e2','to':'e4'}])
    def test_capture(self): self.assertEqual(self.roundtrip('4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1','e4d5')['atomic_actions']['removals'],[{'at':'d5'}])
    def test_castle(self): self.assertEqual(len(self.roundtrip('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1','e1g1')['atomic_actions']['moves']),2)
    def test_en_passant(self): self.assertEqual(self.roundtrip('4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2','e5d6')['atomic_actions']['removals'],[{'at':'d5'}])
    def test_promotion(self): self.assertEqual(self.roundtrip('4k3/P7/8/8/8/8/8/4K3 w - - 0 1','a7a8n')['game_context']['promoted_to'],'knight')
    def test_reject_other_peer(self):
        from interop import decode,make_event
        b=chess.Board(); e=make_event(b,chess.Move.from_uci('e2e4'),'board_03')
        with self.assertRaises(ValueError): decode(b,e,'board_02')
if __name__=='__main__':unittest.main()
