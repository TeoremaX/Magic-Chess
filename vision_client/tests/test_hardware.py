import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from hardware_state import Feedback,frame
class Tests(unittest.TestCase):
    def setUp(self):
        self.s={'mode':'local','match':{},'moves':[],'revision':0,'turn':'white','camera_connected':True,'mqtt_connected':True,'page':0}
    def test_baseline(self):
        f=Feedback(); self.assertIsNone(f.update(self.s));self.assertIsNone(f.update(dict(self.s)))
    def test_reject_once(self):
        f=Feedback();f.update(self.s);s=dict(self.s,confirmation={'count':1,'ok':False});self.assertEqual(f.update(s),'reject');self.assertIsNone(f.update(s))
    def test_rival_once(self):
        f=Feedback();f.update(self.s);s=dict(self.s,expected='e2e4');self.assertEqual(f.update(s),'rival');self.assertIsNone(f.update(s))
    def test_commit_and_check(self):
        for check,mate,expected in [(False,False,'ok'),(True,False,'check'),(True,True,'mate')]:
            with patch('hardware_state.board_info',return_value=('P','e2e4','ULTIMA',check,mate)):
                f=Feedback();f.update(self.s);s=dict(self.s,moves=['e2e4'],revision=1);self.assertEqual(f.update(s),expected);self.assertIsNone(f.update(s));self.assertIsNone(f.update(self.s))
    def test_frame(self):
        with patch('hardware_state.board_info',return_value=('N','g1f3','PROPUESTA',False,False)):
            s=dict(self.s,candidate='g1f3',ready=True);v=frame(s).strip().split('|');self.assertEqual(len(v),13);self.assertEqual(v[:6],['MC2','CONFIRMA','BLANCAS','N','g1f3','PROPUESTA']);self.assertEqual(frame(s,True).split('|')[1],'RECHAZADA')
    def test_actual_chess(self):
        try: import chess
        except ImportError: self.skipTest('python-chess no instalado')
        from hardware_state import board_info
        s=dict(self.s,moves=['e2e4','e7e5','g1f3'],last='g1f3');self.assertEqual(board_info(s)[:3],('N','g1f3','ULTIMA'))
        s.update(expected='b8c6');self.assertEqual(board_info(s)[:3],('n','b8c6','RIVAL'))
if __name__=='__main__':unittest.main()
