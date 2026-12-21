"""Integration with real referee, fake printer and independent camera snapshots."""
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import Future
import chess
import chess.pgn
import app
from vision_state import Gate
from robot_bridge import RobotBridge,profile,CalibratedMarlin
from server_python.path_planner import PathUnavailable

def calibrated(**changes):
    # Synthetic test-only profile, NOT Artillery Genius calibration.
    p=dict(x_min=0,x_max=300,y_min=0,y_max=300,z_min=0,z_max=100,
           cell_size_mm=25,origin_x_mm=45,origin_y_mm=40,tool_offset_x=0,
           tool_offset_y=0,fork_slide_x_mm=0,fork_slide_y_mm=9,z_grab_height=24,
           z_travel_safe=60,xy_feedrate=1000,z_feedrate=500,park_x=290,park_y=290,
           printer_port='fake',printer_baud=115200,actuator_type='static_fork',
           board_color='white',allow_offboard=True)
    p.update(changes);return profile(p)

class FakeRobot(RobotBridge):
    def __init__(self,mode='dry-run'):
        # Fake transport; real serial mode still enforces a calibrated profile.
        super().__init__(mode,calibrated(serial_calibrated=True))
        self.armed=True;self.commands=[]
    def start(self,cmds):
        self.commands.append(cmds);self.future=Future()
    def finish(self,error=None):
        if error:self.future.set_exception(error)
        else:self.future.set_result('transfer')

class RivalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.t=10;self.seq=0
        fields='PATH board mode match expected fault outbox lichess_pending switching gate revision confirmation confirmation_count promotion voice_controller local_result action_busy action_feedback remote lichess azure lichess_status azure_result lichess_result robot robot_pending robot_slot robot_skip'.split()
        self.old={k:getattr(app,k) for k in fields}
        app.PATH=Path(self.tmp.name)/'state.json';app.board=chess.Board();app.board.push_uci('e2e4')
        app.mode='engine';app.match={};app.expected='e7e5';app.fault='';app.outbox=None;app.lichess_pending=None
        app.switching=False;app.gate=Gate(lambda:self.t);app.revision=1;app.confirmation=None;app.confirmation_count=0;app.promotion=None
        app.voice_controller=None;app.local_result=None;app.action_busy=False;app.action_feedback=None;app.remote=None;app.lichess=None;app.azure=None
        app.lichess_status='';app.azure_result=None;app.lichess_result=None
        app.robot=RobotBridge();app.robot_pending=None;app.robot_slot=0;app.robot_skip=None
    def tearDown(self):
        app.robot.close()
        for k,v in self.old.items():setattr(app,k,v)
        self.tmp.cleanup()
    def obs(self,uci=None,delta=0,raw=None,frame=None):
        self.seq+=1;self.t+=delta;b=app.board.copy()
        if uci:b.push_uci(uci)
        return app.observe(app.Observation(client_id='camera123',sequence=self.seq,revision=app.revision,
            frame=self.seq if frame is None else frame,pgn=str(chess.pgn.Game.from_board(b)),
            fen=b.fen(),active=True,snapshot=app.piece_snapshot(b) if raw is None else raw))
    def stable(self,uci=None):
        self.obs(uci);return self.obs(uci,2.1)
    def test_rival_exact_stable_no_manual_or_echo(self):
        self.obs('e7e5')
        self.assertEqual(len(app.board.move_stack),1)
        with self.assertRaises(ValueError):app.confirm()
        s=self.obs('e7e5',2.1)
        self.assertEqual(s['moves'],['e2e4','e7e5']);self.assertIsNone(s['expected'])
        self.assertEqual(s['confirmation']['source'],'vision-rival')
        self.assertIsNone(app.outbox);self.assertIsNone(app.lichess_pending)
        self.stable();self.assertEqual(len(app.board.move_stack),2)
    def test_wrong_uncertain_repeated_frame_no_commit(self):
        self.stable('e7e6');self.assertEqual(len(app.board.move_stack),1)
        b=app.board.copy();b.push_uci('e7e5')
        raw='?'+app.piece_snapshot(b)[1:]
        self.obs('e7e5',raw=raw);self.obs('e7e5',2.1,raw=raw)
        self.assertEqual(len(app.board.move_stack),1)
        self.obs('e7e5',frame=100);self.obs('e7e5',2.1,frame=100)
        self.assertEqual(len(app.board.move_stack),1)
        self.obs('e7e5',frame=101);self.assertEqual(len(app.board.move_stack),2)
    def test_robot_exact_precheck_dispatch_once_completion_then_new_evidence(self):
        app.robot=FakeRobot()
        self.obs();self.assertEqual(app.robot.commands,[])
        self.obs(delta=2.1);self.assertEqual(len(app.robot.commands),1)
        self.assertEqual(app.robot_pending['phase'],'moving')
        self.assertIn('"robot_pending"',app.PATH.read_text())
        self.stable('e7e5');self.assertEqual(len(app.board.move_stack),1)
        self.assertEqual(len(app.robot.commands),1)
        app.robot.finish();app.poll_robot()
        self.assertEqual(app.robot_pending['phase'],'verify')
        self.obs('e7e5');self.assertEqual(len(app.board.move_stack),1)
        self.obs('e7e5',2.1);self.assertEqual(len(app.board.move_stack),2)
        self.assertIsNone(app.robot_pending);self.assertEqual(len(app.robot.commands),1)
    def test_robot_fault_never_commits_or_retries(self):
        app.robot=FakeRobot();self.stable();app.robot.finish(RuntimeError('serial desconectado'));app.poll_robot()
        self.assertTrue(app.fault);self.stable('e7e5')
        self.assertEqual(len(app.board.move_stack),1);self.assertEqual(len(app.robot.commands),1)
        app.printer_recover(app.PrinterAction(confirmed=True))
        self.assertFalse(app.robot.armed);self.assertIsNone(app.robot_pending)
        self.stable('e7e5');self.assertEqual(len(app.board.move_stack),2)
    def test_unarmed_no_motor_and_manual_reproduction_auto_verified(self):
        app.robot=FakeRobot();app.robot.armed=False
        self.stable();self.assertEqual(app.robot.commands,[])
        self.stable('e7e5');self.assertEqual(len(app.board.move_stack),2)
    def test_restart_pending_does_not_replay(self):
        app.robot=FakeRobot();self.stable();app.robot.finish()
        app.robot.future=None;app.robot.armed=False  # interrupted process
        app.load();self.assertIn('reinicio',app.fault);self.stable('e7e5')
        self.assertEqual(len(app.board.move_stack),1)
        self.assertEqual(len(app.robot.commands),1)


    def input_mode(self,mode):
        from hybrid_voice import HybridVoice
        app.voice_controller=HybridVoice(app,lambda:self.t,mode)
        app.voice_controller.set_link(True,'OK',True,4)
        return app.voice_controller

    def test_serial_all_rival_and_input_modes(self):
        from types import SimpleNamespace
        for mode,kind in [('engine','bot'),('azure','bot'),('azure','human'),('lichess','human'),('remote','human')]:
            for entry in ('vision','auto','assisted','fallback'):
                with self.subTest(mode=mode,kind=kind,entry=entry):
                    app.robot.close();app.robot=FakeRobot('serial')
                    app.mode=mode;app.match={'game':'g','kind':kind,'color':'white','board':app.BOARD_ID}
                    app.board=chess.Board();app.board.push_uci('e2e4')
                    app.expected='e7e5';app.gate.clear();app.fault='';app.robot_pending=None;app.robot_skip=None
                    app.azure=SimpleNamespace(online=True);app.lichess=SimpleNamespace(online=True)
                    app.remote=SimpleNamespace(subscribed=True);app.lichess_status='started'
                    voice=self.input_mode(entry)
                    self.assertTrue(app.robot_status()['automatic_rival'])
                    self.assertFalse(voice.status()['can_start'])
                    app.maybe_rival()
                    if entry!='fallback':
                        self.assertEqual(app.robot.commands,[]) # automatic pre-movement check
                        self.stable()
                    self.assertEqual(len(app.robot.commands),1)
                    self.assertEqual(app.robot_pending['phase'],'moving')
                    with self.assertRaises(ValueError):app.confirm(robot_rival=True)
                    with self.assertRaises(ValueError):app.confirm(manual=True)
                    self.assertEqual(app.history(app.board),['e2e4'])
                    app.robot.finish()
                    # No camera observations (or voice confirmations) after transfer.
                    app.gate.clear();app.maybe_rival();app.maybe_rival()
                    self.assertEqual(app.history(app.board),['e2e4','e7e5'])
                    self.assertEqual(app.confirmation['source'],'robot-rival')
                    self.assertIsNone(app.robot_pending);self.assertIsNone(app.expected)
                    self.assertFalse(voice.active);self.assertIsNone(app.outbox);self.assertIsNone(app.lichess_pending)
                    self.assertEqual(len(app.robot.commands),1)

    def test_azure_bot_white_move_headless_worker_and_repeated_history(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        app.robot=FakeRobot('serial');app.mode='azure';app.board=chess.Board();app.expected=None
        app.match={'board':app.BOARD_ID,'game':'','kind':'bot','color':'black'}
        app.azure=SimpleNamespace(online=True);voice=self.input_mode('fallback')
        b=chess.Board();b.push_uci('d2d4')
        event={'game_id':'bot-game','white_board_id':'bot','black_board_id':app.BOARD_ID,
               'white_name':'Bot','black_name':'Jugador','moves':['d2d4'],'fen':b.fen(),'status':'active'}
        app.azure_receive(app.azure,event);app.azure_receive(app.azure,event)
        self.assertEqual(app.expected,'d2d4');self.assertFalse(voice.status()['can_start'])
        # Drive three real worker iterations without sleeping, web, camera or BLE.
        class Steps:
            n=0
            def wait(self,seconds):
                self.n+=1
                if self.n==2:app.robot.finish()
                return self.n>3
        with patch.object(app,'stop_event',Steps()):app.worker()
        app.azure_receive(app.azure,event);app.maybe_rival()
        self.assertEqual(app.history(app.board),['d2d4']);self.assertIsNone(app.expected)
        self.assertEqual(app.confirmation['source'],'robot-rival')
        self.assertEqual(len(app.robot.commands),1);self.assertTrue(voice.status()['can_start'])
        self.assertFalse(app.fault);self.assertIsNone(app.outbox);self.assertIsNone(app.lichess_pending)

    def test_serial_failed_or_changed_transfer_cannot_commit(self):
        for changed in (False,True):
            with self.subTest(changed=changed):
                app.robot.close();app.robot=FakeRobot('serial');app.expected='e7e5';app.fault='';app.robot_pending=None
                app.robot_skip=None;self.input_mode('fallback');app.maybe_rival()
                if changed:
                    app.revision+=1;app.robot.finish()
                else:app.robot.finish(RuntimeError('serial desconectado'))
                app.maybe_rival();app.maybe_rival()
                self.assertEqual(app.history(app.board),['e2e4'])
                self.assertTrue(app.fault);self.assertFalse(app.robot.armed)
                self.assertEqual(len(app.robot.commands),1);self.assertIsNotNone(app.robot_pending)

    def test_serial_unplannable_requires_manual_fallback(self):
        from unittest.mock import patch
        app.robot=FakeRobot('serial');voice=self.input_mode('fallback')
        with patch.object(app.robot,'plan',side_effect=PathUnavailable('Coronacion')):
            app.maybe_rival()
        self.assertEqual(app.robot.commands,[]);self.assertFalse(app.robot_status()['automatic_rival'])
        self.assertTrue(app.robot_status()['manual_required']);self.assertTrue(voice.status()['can_start'])
        self.assertEqual(app.history(app.board),['e2e4'])

    def test_dry_run_fallback_never_commits_or_dispatches(self):
        app.robot=FakeRobot();voice=self.input_mode('fallback')
        self.stable();app.maybe_rival()
        self.assertEqual(app.robot.commands,[]);self.assertTrue(voice.status()['can_start'])
        self.assertFalse(app.robot_status()['automatic_rival']);self.assertEqual(app.history(app.board),['e2e4'])

    def test_real_bridge_serial_executor_with_fake_marlin(self):
        class Printer:
            def __init__(self,settings):self.transfers=[];self.homed=False
            def home(self):self.homed=True
            def execute_transfer(self,waypoints,park_after=True):self.transfers.append((waypoints,park_after))
            def close(self):pass
        app.robot=RobotBridge('serial',calibrated(serial_calibrated=True),factory=Printer)
        app.robot.arm();app.robot.future.result(timeout=2)
        self.assertEqual(app.robot.poll(),'home');self.assertTrue(app.robot.printer.homed)
        self.input_mode('fallback');app.maybe_rival()
        self.assertEqual(app.history(app.board),['e2e4'])
        app.robot.future.result(timeout=2)
        app.maybe_rival();app.maybe_rival()
        self.assertEqual(app.history(app.board),['e2e4','e7e5'])
        self.assertEqual(len(app.robot.printer.transfers),1)
        self.assertTrue(app.robot.printer.transfers[0][1]) # final transfer parks
        self.assertEqual(app.confirmation['source'],'robot-rival')

    def test_serial_restart_pending_cannot_replay_or_commit(self):
        app.robot=FakeRobot('serial');self.input_mode('fallback');app.maybe_rival()
        app.robot.finish();app.robot.future=None;app.robot.armed=False
        app.load();app.maybe_rival()
        self.assertIn('reinicio',app.fault)
        self.assertEqual(app.history(app.board),['e2e4']);self.assertEqual(len(app.robot.commands),1)

class PlanTests(unittest.TestCase):
    def test_capture_then_move_and_castle(self):
        r=RobotBridge('dry-run',calibrated())
        try:
            b=chess.Board('4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1')
            cmds,n=r.plan(b,chess.Move.from_uci('e4d5'),0)
            self.assertEqual([x['action'] for x in cmds],['capture','move']);self.assertEqual(n,1)
            castle=chess.Board('4k3/8/8/8/8/8/8/4K2R w K - 0 1')
            cmds,n=r.plan(castle,chess.Move.from_uci('e1g1'),0)
            self.assertEqual(len(cmds),2);self.assertEqual(n,0)
        finally:r.close()
    def test_bounds_and_manual_promotion(self):
        r=RobotBridge('dry-run',calibrated(x_max=210,park_x=200))
        try:
            b=chess.Board('4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1')
            with self.assertRaises(PathUnavailable):r.plan(b,chess.Move.from_uci('e4d5'),0)
            promo=chess.Board('4k3/P7/8/8/8/8/8/4K3 w - - 0 1')
            with self.assertRaises(PathUnavailable):r.plan(promo,chess.Move.from_uci('a7a8q'),0)
        finally:r.close()

    def test_driver_moves_and_waits_with_calibrated_park(self):
        from server_python.printer_driver import StaticForkActuator
        r=RobotBridge('dry-run',calibrated(park_x=200,park_y=190,tool_offset_y=-3))
        try:
            b=chess.Board();commands,_=r.plan(b,chess.Move.from_uci('e2e4'),0)
            printer=CalibratedMarlin.__new__(CalibratedMarlin)
            printer.settings=r.settings;printer.actuator=StaticForkActuator()
            lines=[];printer.send_gcode=lambda cmd,*args,**kwargs:lines.append(cmd)
            printer.execute_transfer(commands[0]['waypoints'])
            self.assertIn('G1 X200.00 Y193.00 F1000',lines)
            self.assertEqual(lines[-1],'M400')
            self.assertTrue(all(not line.startswith(('M104','M109','M140','M190')) for line in lines))
            with self.assertRaises(PathUnavailable):printer.move_xy_board(310,10)
        finally:r.close()
