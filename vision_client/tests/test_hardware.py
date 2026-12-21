import sys,unittest,asyncio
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
    def test_confirmed_move_feedback_for_every_mode(self):
        for mode,kind in [('local','human'),('engine','human'),('remote','human'),('lichess','human'),('azure','human'),('azure','bot')]:
            with self.subTest(mode=mode,kind=kind):
                baseline=dict(self.s,mode=mode,match={'game':'g','kind':kind})
                f=Feedback();self.assertIsNone(f.update(baseline))
                self.assertIsNone(f.update(dict(baseline,ready=True,candidate='e2e4')))
                confirmed=dict(baseline,moves=['e2e4'],revision=1,last='e2e4')
                self.assertEqual(f.update(confirmed),'ok');self.assertIsNone(f.update(confirmed))
    def test_robot_status_takes_priority_over_voice_fallback(self):
        s=dict(self.s,moves=['e2e4'],expected='e7e5',turn='black',voice={'manual':True},robot={'automatic_rival':True},camera_connected=False)
        self.assertEqual(frame(s).split('|')[1],'ESPERA ROBOT')
        s['robot']['pending']={'phase':'moving'}
        self.assertEqual(frame(s).split('|')[1],'IMPRESORA')
    def test_buzzer_probe_wire_message(self):
        from ble_common import send_sound
        from ble_protocol import ENCODER_RX
        class Client:
            async def write_gatt_char(self,char,data,response):
                self.last=(char,data,response)
        c=Client()
        asyncio.run(send_sound(c,ENCODER_RX,'demo'))
        self.assertEqual(c.last,(ENCODER_RX,b'SOUND|demo\n',True))
if __name__=='__main__':unittest.main()
