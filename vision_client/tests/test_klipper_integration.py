"""Real Vision/teammate driver integration against a local fake Moonraker, no hardware."""
import json
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from types import SimpleNamespace
import chess
import pytest
import app
from robot_bridge import RobotBridge, klipper_settings
from klipper_backend.config import settings_from_mapping
from klipper_backend.printer_driver import KlipperPrinter
from server_python.path_planner import PathUnavailable
import test_rival_robot as _rival_tests


def settings(**overrides):
    values = {"MAGIC_MOTION_CALIBRATED":"1", "MAGIC_MOONRAKER_URL":"http://127.0.0.1:1",
              "MAGIC_BOARD_ORIGIN_Y_MM":"30", "MAGIC_MOTION_Y_MAX_MM":"340",
              "MAGIC_GRAVEYARD_ROW1_Y_MM":"260", "MAGIC_GRAVEYARD_ROW2_Y_MM":"285",
              "MAGIC_GRAVEYARD_ROW3_Y_MM":"310"}
    values.update(overrides)
    # Synthetic test geometry, never configure on hardware.
    return settings_from_mapping(values)


@pytest.fixture
def moonraker():
    class State:
        scripts = []
        calls = []
        homed = "xyz"
        fail_at = None
    state = State()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def respond(self, obj, status=200):
            body=json.dumps(obj).encode()
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            state.calls.append(self.path)
            self.respond({"result":{"status":{"toolhead":{"homed_axes":state.homed}}}})
        def do_POST(self):
            assert self.path=="/printer/gcode/script"
            state.scripts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["script"])
            if state.fail_at==len(state.scripts):
                self.respond({"error":"fake disconnect"},500)
            else:self.respond({"result":"ok"})
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    state.url=f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown();server.server_close();thread.join()


def test_calibration_required_and_exact_override(tmp_path):
    p=tmp_path/"local.env"
    p.write_text("MAGIC_MOTION_CALIBRATED=0\nMAGIC_MOONRAKER_URL=http://printer.local\n")
    with pytest.raises(ValueError):klipper_settings(str(p))
    p.write_text("MAGIC_MOTION_CALIBRATED=1\nMAGIC_MOONRAKER_URL=http://printer.local\nMAGIC_FORK_APPROACH_MM=26.5\n")
    cfg=klipper_settings(str(p))
    assert cfg.fork_approach_mm==26.5
    assert cfg.graveyard_row3_y_mm==297
    with pytest.raises(ValueError):klipper_settings(str(tmp_path/"missing.env"))



def test_profile_windows_bom_and_invalid_wrappers(tmp_path):
    p=tmp_path/"calibracion_pinza.env"
    values="MAGIC_MOTION_CALIBRATED=1\nMAGIC_MOONRAKER_URL=http://printer.local\n"
    p.write_text(values,encoding="utf-8-sig")
    assert klipper_settings(str(p)).motion_calibrated
    p.write_text(values + "not a valid statement!\n")
    with pytest.raises(ValueError,match="lineas 3"):
        klipper_settings(str(p))
    p.write_text(values + "MAGIC_MOTION_CALIBRATED=1\n")
    with pytest.raises(ValueError,match="duplicada"):
        klipper_settings(str(p))


def test_launcher_explicit_profile_does_not_mutate_environment(monkeypatch,tmp_path):
    import start_magic_chess as launcher
    target=tmp_path/"calibracion_pinza.env"
    target.write_text("# local profile")
    monkeypatch.setattr(launcher,"LOCAL_KLIPPER_PROFILE",target)
    old={"VISION_PRINTER_MODE":"off","VISION_KLIPPER_ENV":"other.env","VISION_REMOTE_PASSWORD":"test"}
    env=launcher.child_environment(True,old,klipper=True,voice_local=True)
    assert env["VISION_PRINTER_MODE"]=="klipper"
    assert env["VISION_KLIPPER_ENV"]==str(target)
    assert env["VISION_PRINTER_VOICE_LOCAL"]=="1"
    assert env["VISION_REMOTE_PASSWORD"]=="test"
    assert old["VISION_PRINTER_MODE"]=="off"
    assert target.read_text()=="# local profile"
    assert launcher.child_environment(False,old)["VISION_PRINTER_MODE"]=="off"


def test_joel_updated_example_rear_park_and_both_opening_colors(tmp_path):
    from pathlib import Path
    from dotenv import dotenv_values
    sample=Path(__file__).resolve().parents[2]/"calibracion_pinza.env.example"
    profile=dotenv_values(sample)
    assert profile["MAGIC_MOTION_CALIBRATED"]=="0"
    with pytest.raises(ValueError):klipper_settings(str(sample))
    # TEST ONLY: never set the calibration flag on the distributed example.
    p=tmp_path/"synthetic.env"
    profile["MAGIC_MOTION_CALIBRATED"]="1"
    p.write_text("\n".join(f"{key}={value}" for key,value in profile.items()))
    cfg=klipper_settings(str(p))
    assert (cfg.park_x_mm,cfg.vision_park_y_mm,cfg.vision_park_z_mm)==(7.7,300.,55.)
    assert (cfg.fork_approach_mm,cfg.fork_release_retreat_y_mm)==(12.,12.)
    assert cfg.fork_xy_travel_feedrate==3000
    assert cfg.graveyard_z_mm==9.0
    robot=RobotBridge("klipper",cfg)
    try:
        # Planning includes a no-op preflight of every G-code and park command.
        for own_first in [False,True]:
            board=chess.Board()
            if own_first:board.push_uci("e2e4")
            for move in board.legal_moves:
                commands,_=robot.plan(board,move,0)
                assert commands
        driver=KlipperPrinter(cfg)
        sent=[]
        driver.send_gcode=lambda command,*a,**kw:sent.append(command)
        driver.park_for_vision()
        assert sent[-2]=="G1 X7.70 Y300.00 F3000"
        assert not any(line.startswith("G28") for line in sent)
    finally:robot.close()


def test_http_arm_read_only_and_move_parks(moonraker):
    r=RobotBridge("klipper",settings(MAGIC_MOONRAKER_URL=moonraker.url))
    try:
        assert not moonraker.calls and not moonraker.scripts
        r.arm();r.future.result(timeout=3);assert r.poll()=="home"
        assert r.armed and moonraker.calls==["/printer/objects/query?toolhead"]
        assert not moonraker.scripts
        b=chess.Board();m=chess.Move.from_uci("e2e4")
        commands,n=r.plan(b,m,0)
        assert n==0 and not moonraker.scripts
        r.start(commands);r.future.result(timeout=5);assert r.poll()=="transfer"
        assert len(moonraker.calls)==2
        assert moonraker.scripts[-1]=="M400"
        assert any("Y0.00" in line for line in moonraker.scripts[-4:])
        assert not any(line.startswith(("G28","M104","M109","M140","M190")) for line in moonraker.scripts)
    finally:r.close()


def test_no_homing_or_motion_after_xyz_lost(moonraker):
    r=RobotBridge("klipper",settings(MAGIC_MOONRAKER_URL=moonraker.url))
    try:
        r.arm();r.future.result(timeout=3);r.poll()
        moonraker.homed="xy"
        b=chess.Board();cmds,_=r.plan(b,chess.Move.from_uci("e2e4"),0)
        r.start(cmds)
        with pytest.raises(RuntimeError):r.future.result(timeout=3)
        with pytest.raises(RuntimeError):r.poll()
        assert not moonraker.scripts
    finally:r.close()


@pytest.mark.parametrize("fen,uci,actions",[
    ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1","e4d5",["capture","move"]),
    ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1","e5d6",["capture","move"]),
    ("4k3/8/8/8/8/8/8/4K2R w K - 0 1","e1g1",["move","move"]),
    ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1","a7a8q",["promotion_reserve","promotion_pawn"]),
])
def test_full_plan_preflight(fen,uci,actions):
    r=RobotBridge("klipper",settings(MAGIC_PROMOTION_AUTO="1"))
    try:
        b=chess.Board(fen);m=chess.Move.from_uci(uci)
        cmds,n=r.plan(b,m,0)
        assert [x["action"] for x in cmds]==actions
        r.reserve(b,m,cmds)
        if "capture" in actions:assert r.inventory[0]=="p"
        if "promotion_pawn" in actions:assert r.inventory[28]=="P"
        assert "z_mm" in cmds[0]["waypoints"][0]
    finally:r.close()


def test_default_first_rank_out_of_bounds_is_manual_not_invented():
    r=RobotBridge("klipper",settings_from_mapping({"MAGIC_MOTION_CALIBRATED":"1"}))
    try:
        b=chess.Board()
        with pytest.raises(PathUnavailable):r.plan(b,chess.Move.from_uci("g1f3"),0)
    finally:r.close()


class FakeKlipper(RobotBridge):
    def __init__(self):
        super().__init__("klipper",settings())
        self.armed=True;self.commands=[]
    def start(self,cmds):
        self.commands.append(cmds);self.future=Future()
    def finish(self,error=None):
        if error:self.future.set_exception(error)
        else:self.future.set_result("transfer")


# Reuse the same isolated real referee fixture, without inheriting or rerunning
# its legacy test suite. Tests below exercise the actual Klipper mode.
@pytest.fixture
def referee():
    case=_rival_tests.RivalTests()
    case.setUp()
    app.robot=FakeKlipper()
    try:yield case
    finally:case.tearDown()


@pytest.mark.parametrize("mode,kind",[("engine","bot"),("azure","bot"),("azure","human"),("lichess","human"),("remote","human")])
@pytest.mark.parametrize("entry",["vision","auto","assisted","fallback"])
@pytest.mark.parametrize("own_color",["white","black"])
def test_rival_automatic_in_every_game_and_input_mode(referee,mode,kind,entry,own_color):
    app.mode=mode;app.match={"game":"g","kind":kind,"color":own_color,"board":app.BOARD_ID}
    if own_color=="black":
        app.board=chess.Board();app.expected="e2e4"
    before=app.history(app.board);uci=app.expected
    assert app.expected_required() and not app.local_turn()
    app.azure=SimpleNamespace(online=True);app.lichess=SimpleNamespace(online=True)
    app.remote=SimpleNamespace(subscribed=True);app.lichess_status="started"
    referee.input_mode(entry)
    app.maybe_rival()
    if entry!="fallback":
        assert app.robot.commands==[]
        referee.stable()
    assert len(app.robot.commands)==1
    assert app.robot_pending["phase"]=="moving"
    assert app.robot_pending["uci"]==uci
    assert app.history(app.board)==before
    app.robot.finish()
    app.maybe_rival();app.maybe_rival()
    assert app.history(app.board)==before+[uci]
    assert app.local_turn() and not app.expected_required()
    assert app.confirmation["source"]=="robot-rival"
    assert app.robot_pending is None and app.outbox is None and app.lichess_pending is None
    assert len(app.robot.commands)==1


@pytest.mark.parametrize("own_color",["white","black"])
def test_engine_actual_endpoint_and_worker_both_colors(referee,monkeypatch,own_color):
    from stockfish_auto import request_if_due
    from unittest.mock import MagicMock
    from fastapi import HTTPException
    # Test the actual reset endpoint, not just a synthetic match.color.
    monkeypatch.setattr(app,"archive_confirmed",lambda:None)
    monkeypatch.setattr(app,"close_links",lambda:None)
    monkeypatch.setattr(app,"open_link",lambda:None)
    monkeypatch.setattr(app,"game_id",app.game_id)
    monkeypatch.setattr(app,"game_date",app.game_date)
    app.do_reset(app.Reset(mode="engine",confirmed=True,color=own_color))
    assert app.match["color"]==own_color
    if own_color=="white":
        with pytest.raises(HTTPException):app.engine_api()
        assert not request_if_due(app)
        referee.stable("e2e4");app.confirm()
    uci="e7e5" if own_color=="white" else "e2e4"
    engine=MagicMock()
    engine.play.return_value=SimpleNamespace(move=chess.Move.from_uci(uci))
    context=MagicMock();context.__enter__.return_value=engine
    monkeypatch.setattr(chess.engine.SimpleEngine,"popen_uci",lambda *_a,**_k:context)
    assert request_if_due(app)
    assert app.expected==uci
    assert not request_if_due(app)
    referee.input_mode("fallback");app.maybe_rival()
    assert app.robot_pending["uci"]==uci
    app.robot.finish();app.maybe_rival()
    assert app.local_turn() and app.expected is None
    assert not request_if_due(app)
    with pytest.raises(HTTPException):app.engine_api()
    assert engine.play.call_count==1 and len(app.robot.commands)==1
    # A human manual move is never sent back to the printer, regardless of color.
    referee.input_mode("vision")
    referee.stable("g1f3" if own_color=="white" else "e7e5")
    app.confirm()
    assert len(app.robot.commands)==1
    assert app.expected_required()


def test_azure_assigns_white_bot_and_first_move_to_real_klipper(referee,moonraker):
    app.robot.close();app.robot=RobotBridge("klipper",settings(MAGIC_MOONRAKER_URL=moonraker.url))
    app.robot.arm();app.robot.future.result(timeout=3);app.robot.poll()
    app.mode="azure";app.board=chess.Board();app.expected=None
    app.match={"board":app.BOARD_ID,"game":"","kind":"bot","color":"random"}
    app.azure=SimpleNamespace(online=True)
    referee.input_mode("fallback")
    official=chess.Board();official.push_uci("e2e4")
    payload={"game_id":"bot-white","white_board_id":"bot","black_board_id":app.BOARD_ID,
             "white_name":"Bot","black_name":"Jugador","moves":["e2e4"],"fen":official.fen(),"status":"active"}
    app.azure_receive(app.azure,payload)
    assert app.match["color"]=="black" and app.expected=="e2e4"
    app.maybe_rival()
    assert app.robot_pending["uci"]=="e2e4"
    app.azure_receive(app.azure,payload)
    app.robot.future.result(timeout=5);app.maybe_rival();app.azure_receive(app.azure,payload);app.maybe_rival()
    assert app.board.fen()==official.fen() and app.local_turn()
    assert app.robot_pending is None and app.expected is None and not app.fault
    assert moonraker.scripts.count("G90")==1 and len(moonraker.calls)==2


@pytest.mark.parametrize("entry",["assisted","fallback"])
@pytest.mark.parametrize("mode",["local","azure"])
def test_own_voice_moves_only_after_authorization_and_publish_after_motion(referee,monkeypatch,entry,mode):
    monkeypatch.setenv("VISION_PRINTER_VOICE_LOCAL","1")
    app.board=chess.Board();app.mode=mode;app.expected=None
    app.match={"game":"g","color":"white","board":app.BOARD_ID}
    app.azure=SimpleNamespace(online=True)
    voice=referee.input_mode(entry)
    if entry!="fallback":referee.stable()
    voice.origin=voice.signature();voice.owner=app.gate.owner;voice.choices=["e2e4"]
    voice.deadline=referee.t+100
    voice.phase="proposal"
    if entry=="fallback":
        voice.manual_ack=True;voice.phase="manual_approved"
        app.confirm_with_feedback("voice-manual")
    else:voice.authorize()
    assert app.robot_pending["local"]
    assert app.history(app.board)==[] and app.lichess_pending is None
    assert len(app.robot.commands)==1
    app.robot.finish();app.maybe_rival();app.maybe_rival()
    assert app.robot_pending is None
    if mode=="local":assert app.history(app.board)==["e2e4"]
    else:assert app.lichess_pending["uci"]=="e2e4" and app.history(app.board)==[]
    assert app.confirmation["source"]=="robot-local"
    assert len(app.robot.commands)==1


def test_failed_moonraker_never_accepts_move(referee,moonraker):
    app.robot.close();app.robot=RobotBridge("klipper",settings(MAGIC_MOONRAKER_URL=moonraker.url))
    app.robot.arm();app.robot.future.result(timeout=3);app.robot.poll()
    referee.input_mode("fallback");moonraker.fail_at=4
    app.maybe_rival()
    with pytest.raises(RuntimeError):app.robot.future.result(timeout=5)
    app.maybe_rival();app.maybe_rival()
    assert app.fault and not app.robot.armed
    assert app.history(app.board)==["e2e4"]
    assert len(moonraker.scripts)==4 and app.robot_pending is not None


def test_complete_azure_bot_game_with_physical_transport(referee,moonraker,monkeypatch):
    """Four legal half-moves through the real HTTP transport, simulated Azure history."""
    monkeypatch.setenv("VISION_PRINTER_VOICE_LOCAL","1")
    app.robot.close();app.robot=RobotBridge("klipper",settings(MAGIC_MOONRAKER_URL=moonraker.url))
    app.robot.arm();app.robot.future.result(timeout=3);app.robot.poll()
    app.board=chess.Board();app.mode="azure";app.expected=None
    app.match={"board":app.BOARD_ID,"game":"","kind":"bot","color":"white"}
    app.azure=SimpleNamespace(online=True)
    voice=referee.input_mode("fallback")
    official=chess.Board()
    def feed():
        app.azure_receive(app.azure,{"game_id":"bot-test","white_board_id":app.BOARD_ID,
            "black_board_id":"bot","white_name":"Jugador","black_name":"Bot",
            "moves":app.history(official),"fen":official.fen(),
            "status":"finished" if official.is_game_over() else "active",
            "result":official.result(),"result_reason":"mate" if official.is_game_over() else None})
    feed()
    for own,rival in [("f2f3","e7e5"),("g2g4","d8h4")]:
        voice.origin=voice.signature();voice.origin_expected=None;voice.choices=[own];voice.index=0
        voice.deadline=referee.t+100;voice.manual_ack=True;voice.phase="manual_approved"
        app.confirm_with_feedback("voice-manual")
        assert app.lichess_pending is None
        app.robot.future.result(timeout=5);app.maybe_rival()
        assert app.lichess_pending["uci"]==own
        official.push_uci(own);feed()
        assert app.board.fen()==official.fen()
        official.push_uci(rival);feed();feed()
        app.maybe_rival()
        assert app.robot_pending["uci"]==rival
        app.robot.future.result(timeout=5);app.maybe_rival();feed()
        assert app.board.fen()==official.fen() and not app.fault
    assert app.board.is_checkmate() and app.status()["outcome"]=="0-1"
    assert app.robot_pending is None and app.lichess_pending is None
    assert len(moonraker.calls)==5 # arm + four transfers, absolutely no duplicate
    assert moonraker.scripts.count("G90")==4


def test_hand_move_does_not_repeat_with_voice_local_enabled(referee,monkeypatch):
    monkeypatch.setenv("VISION_PRINTER_VOICE_LOCAL","1")
    app.board=chess.Board();app.mode="local";app.expected=None
    referee.input_mode("vision")
    referee.stable("e2e4");app.confirm()
    assert app.history(app.board)==["e2e4"] and not app.robot.commands
