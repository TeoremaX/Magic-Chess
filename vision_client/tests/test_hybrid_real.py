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
        fields='PATH board mode match expected fault outbox lichess_pending switching gate revision confirmation confirmation_count promotion voice_controller local_result action_busy action_feedback seen_ids page lichess azure lichess_status azure_result lichess_result remote'.split()
        self.old={k:getattr(app,k) for k in fields}
        from collections import deque
        app.PATH=Path(self.temp.name)/'state.json';app.board=chess.Board();app.mode='local';app.match={};app.expected=None
        app.fault='';app.outbox=None;app.lichess_pending=None;app.switching=False;app.gate=Gate(lambda:self.t)
        app.revision=0;app.confirmation=None;app.confirmation_count=0;app.promotion=None;app.local_result=None
        app.action_busy=False;app.action_feedback=None;app.seen_ids=deque(maxlen=256);app.page=0
        app.lichess=None;app.azure=None;app.remote=None;app.lichess_status='';app.azure_result=None;app.lichess_result=None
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

    def speak_fallback(self,label):
        from voice_radio import process_result
        self.t+=5;ticket=self.v.claim();self.assertIsNotNone(ticket)
        self.v.capture_started(ticket,3);self.t+=3
        process_result(self.a,self.v,ticket,dict(kind=2,label=label,confidence=.99))
        return ticket

    def test_fallback_local_keeps_official_state_without_camera(self):
        self.v.set_mode('fallback');self.v.start()
        for label in ('eco','dos','eco','cuatro'):self.speak_fallback(label)
        self.assertEqual(self.a.history(self.a.board),[])
        with self.assertRaises(ValueError):self.a.confirm()
        ticket=self.speak_fallback('confirmar')
        self.assertEqual(self.a.history(self.a.board),['e2e4'])
        self.assertEqual(self.a.confirmation['source'],'voice-manual')
        self.assertFalse(self.a.gate.synchronized(self.a.piece_snapshot(self.a.board)))
        self.assertFalse(self.v.active)
        from voice_radio import process_result
        process_result(self.a,self.v,ticket,dict(kind=2,label='confirmar',confidence=1))
        self.assertEqual(self.a.history(self.a.board),['e2e4'])

    def test_fallback_engine_only_acknowledges_expected_move(self):
        self.a.mode='engine';self.a.board.push_uci('e2e4')
        self.v.set_mode('fallback')
        self.assertRaises(ValueError,self.v.start)
        self.a.expected='e7e5';self.v.start()
        self.assertEqual(self.v.proposed,'e7e5')
        self.speak_fallback('confirmar')
        self.assertEqual(self.a.history(self.a.board),['e2e4','e7e5'])
        self.assertIsNone(self.a.expected)

    def test_fallback_lichess_waits_for_official_ack(self):
        from types import SimpleNamespace
        a=self.a;a.mode='lichess';a.match={'game':'test-game','color':'white','board':a.BOARD_ID}
        a.lichess=SimpleNamespace(online=True);a.lichess_status='started'
        self.v.set_mode('fallback');self.v.start()
        for label in ('eco','dos','eco','cuatro','confirmar'):self.speak_fallback(label)
        self.assertEqual(a.history(a.board),[])
        self.assertEqual(a.lichess_pending['uci'],'e2e4')
        with self.assertRaises(ValueError):self.v.start()
        a.lichess_receive(['e2e4','e7e5'],'started')
        self.assertEqual(a.history(a.board),['e2e4'])
        self.assertEqual(a.expected,'e7e5')
        self.v.start();self.assertEqual(self.v.proposed,'e7e5')
        self.speak_fallback('confirmar')
        self.assertEqual(a.history(a.board),['e2e4','e7e5'])
        self.assertIsNone(a.lichess_pending)

    def test_fallback_azure_waits_for_official_ack(self):
        from types import SimpleNamespace
        a=self.a;a.mode='azure';a.match={'game':'','color':'random','board':a.BOARD_ID}
        a.azure=SimpleNamespace(online=True)
        def receive(moves):
            b=chess.Board()
            for u in moves:b.push_uci(u)
            a.azure_receive(a.azure,{'game_id':'game-123','white_board_id':a.BOARD_ID,'black_board_id':'board_02','white_name':'Teo','black_name':'Rival','moves':moves,'fen':b.fen(),'status':'active','result':None})
        receive([]);self.v.set_mode('fallback');self.v.start()
        for label in ('eco','dos','eco','cuatro','confirmar'):self.speak_fallback(label)
        self.assertEqual(a.history(a.board),[])
        self.assertEqual(a.lichess_pending['uci'],'e2e4')
        receive([]);self.assertIsNotNone(a.lichess_pending)
        with self.assertRaises(ValueError):self.v.start()
        receive(['e2e4','e7e5']);self.assertEqual(a.history(a.board),['e2e4'])
        self.v.start();self.assertEqual(self.v.proposed,'e7e5')
        self.speak_fallback('confirmar')
        self.assertEqual(a.history(a.board),['e2e4','e7e5'])
        self.assertIsNone(a.lichess_pending)


    def test_guided_duration_and_prompt_consistent_in_all_game_modes(self):
        from types import SimpleNamespace
        from edge_voice.voice_ble_protocol import capture_duration,decode,PACKET
        a=self.a
        # Both Azure human and bot use the same mode but different match metadata.
        for mode,kind in [('local','human'),('engine','human'),('remote','human'),
                          ('lichess','human'),('azure','human'),('azure','bot')]:
            for entry in ('auto','assisted','fallback','vision'):
                with self.subTest(mode=mode,kind=kind,entry=entry):
                    self.v.cancel();self.v.mode=entry;a.gate.clear();a.mode=mode
                    a.match={'game':'test','color':'white','kind':kind,'board':a.BOARD_ID}
                    a.remote=SimpleNamespace(subscribed=True)
                    a.lichess=SimpleNamespace(online=True);a.lichess_status='started'
                    a.azure=SimpleNamespace(online=True);a.expected=None
                    self.stable()
                    self.v.set_link(True,'OK',True,4)
                    if entry=='vision':
                        self.assertRaises(ValueError,self.v.start);continue
                    self.v.start()
                    for _ in range(3):self.observe(delta=1)
                    ticket=self.v.claim();self.assertIsNotNone(ticket)
                    self.assertEqual(self.v.view()['selected'],'PREPARATE')
                    # Health/ACK contain the actual 4 seconds; old 3 s ACKs have ms=0.
                    ack=decode(PACKET.pack(b'V\x01',4,3,44,255,0,4000,0,0,0))
                    self.v.capture_started(ticket,capture_duration(ack),self.t-.8)
                    web=self.v.status()
                    self.assertEqual(web['window_seconds'],4)
                    self.assertAlmostEqual(web['capture_seconds'],3.2)
                    self.assertEqual(web['phase'],'listening')
                    self.assertEqual(self.v.view(update_phase=False)['selected'],'HABLA AHORA')
                    for _ in range(4):self.observe(delta=1)
                    self.assertEqual(self.v.status()['phase'],'processing')
                    self.assertEqual(self.v.view(update_phase=False)['selected'],'PROCESANDO')
                    self.v.result(ticket,dict(kind=2,label='eco',confidence=.99))
                    self.assertEqual(self.v.partial,'e')
