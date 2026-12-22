"""Optional local Marlin/Klipper bridge. The vision referee is the only chess authority.

No implicit serial connection, homing or movement at startup. A calibrated
profile and an explicit arm/home request are required; dry-run never sends G-code.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import json
import math
import sys
import os

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from server_python.path_planner import plan_actions, PathUnavailable
from server_python.printer_driver import MarlinPrinter, PrinterError
from interop import make_event
import chess
from urllib.parse import urlparse
from dotenv.parser import parse_stream
from klipper_backend.config import settings_from_mapping
from klipper_backend.printer_driver import KlipperPrinter
from klipper_backend.path_planner import (
    plan_actions as klipper_plan_actions, PathUnavailable as KlipperPathUnavailable,
    GRAVEYARD_CAPTURE_CAPACITY, INITIAL_RESERVE_PIECE_TYPES, INITIAL_RESERVE_COLORS,
)


class CalibratedMarlin(MarlinPrinter):
    """Reuse the existing transfer/actuator implementation, not X2 limits/park."""
    def move_xy_board(self, x, y):
        x -= self.settings.tool_offset_x
        y -= self.settings.tool_offset_y
        check_xy(self.settings, x, y)
        self.send_gcode(f"G1 X{x:.2f} Y{y:.2f} F{self.settings.xy_feedrate}")
        self.send_gcode("M400")

    def move_z(self, z):
        if not self.settings.z_min <= z <= self.settings.z_max:
            raise PrinterError("Z fuera del perfil calibrado")
        self.send_gcode(f"G1 Z{z:.2f} F{self.settings.z_feedrate}")
        self.send_gcode("M400")

    def park(self):
        self.move_z(self.settings.z_travel_safe)
        self.move_xy_board(self.settings.park_x, self.settings.park_y)


def check_xy(p, x, y):
    if not (p.x_min <= x <= p.x_max and p.y_min <= y <= p.y_max):
        raise PathUnavailable("Coordenada XY fuera del perfil calibrado")


def profile(data):
    numeric = ('x_min','x_max','y_min','y_max','z_min','z_max','cell_size_mm',
               'origin_x_mm','origin_y_mm','tool_offset_x','tool_offset_y',
               'fork_slide_x_mm','fork_slide_y_mm','z_travel_safe','z_grab_height',
               'xy_feedrate','z_feedrate','park_x','park_y')
    vals = {}
    for key in numeric:
        v = data[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"Falta valor calibrado: {key}")
        vals[key] = v
    p = SimpleNamespace(**vals)
    p.printer_port = data.get('printer_port','')
    p.printer_baud = data.get('printer_baud')
    p.actuator_type = data.get('actuator_type')
    p.board_color = data.get('board_color')
    p.allow_offboard = data.get('allow_offboard') is True
    p.serial_calibrated = data.get('serial_calibrated') is True
    if not (p.x_min < p.x_max and p.y_min < p.y_max and
            p.z_min <= p.z_grab_height < p.z_travel_safe <= p.z_max and
            p.cell_size_mm > 0 and p.xy_feedrate > 0 and p.z_feedrate > 0):
        raise ValueError("Limites/alturas/velocidades invalidos")
    if p.board_color not in ('white','black') or p.actuator_type not in ('static_fork','gripper','magnet'):
        raise ValueError("Configura orientacion fisica y efector")
    check_xy(p,p.park_x-p.tool_offset_x,p.park_y-p.tool_offset_y)
    return p


def klipper_settings(path):
    # The teammate's measured configuration is copied locally, never committed.
    # Require explicit operator attestation in that file; don't enable motion
    # because a sample/default profile happens to parse.
    if not path or not Path(path).is_file():
        raise ValueError("Falta VISION_KLIPPER_ENV: archivo .env calibrado de la impresora")
    # Reject pasted shell/Python wrappers rather than silently ignoring them.
    # Accept a UTF-8 BOM from Windows editors, but never rewrite the profile.
    with Path(path).open(encoding="utf-8-sig") as source:
        entries=list(parse_stream(source))
    malformed=[str(entry.original.line) for entry in entries if entry.error]
    if malformed:
        raise ValueError(f"Formato incorrecto en {Path(path).name}, lineas {', '.join(malformed)}. "
                         "El archivo debe contener solo claves MAGIC_*, sin comandos o bloques de codigo.")
    values={}
    for entry in entries:
        key=entry.key
        if key and key.startswith("MAGIC_") and entry.value is not None:
            if key in values:
                raise ValueError(f"Clave de calibracion duplicada: {key}")
            values[key]=entry.value
    if values.get("MAGIC_MOTION_CALIBRATED", "").lower() not in ("1", "true", "yes"):
        raise ValueError("La calibracion fisica debe estar verificada (MAGIC_MOTION_CALIBRATED=1)")
    if not values.get("MAGIC_MOONRAKER_URL"):
        raise ValueError("Falta MAGIC_MOONRAKER_URL del controlador real")
    # The teammate's Settings defaults and local overrides are kept exactly;
    # do not require the operator to reenter values already calibrated there.
    # Game identity is owned by Vision, not the standalone server.
    values["MAGIC_MODE"] = "local"
    p = settings_from_mapping(values)
    url = urlparse(p.moonraker_url)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("MAGIC_MOONRAKER_URL debe ser la raiz HTTP(S) de Moonraker")
    if not p.printer_enabled or not p.motion_calibrated or p.actuator_type != "static_fork":
        raise ValueError("Klipper requiere la horquilla calibrada y MAGIC_PRINTER_ENABLED=1")
    return p


def plan_klipper(p, board, move, slot, inventory):
    actions = make_event(board, move, 'robot')['atomic_actions']
    promotion_piece = None
    reserve = None
    if move.promotion:
        if p.promotion_auto_enabled:
            piece = chess.Piece(move.promotion, board.turn).symbol()
            stock = {k: chess.Piece(chess.PIECE_NAMES.index(v), INITIAL_RESERVE_COLORS[k]=="white").symbol()
                     for k,v in INITIAL_RESERVE_PIECE_TYPES.items()}
            stock.update(inventory)
            reserve = next((k for k,v in sorted(stock.items()) if v==piece), None)
            promotion_piece = chess.piece_name(move.promotion)
        if reserve is None:
            raise PathUnavailable("Coronacion: no hay reserva fisica confirmada; sustituye la pieza manualmente")
    try:
        cmds = klipper_plan_actions(
            actions, {chess.square_name(s) for s in board.piece_map()},
            allow_offboard=p.allow_offboard, overhead=True,
            available_graveyard_slots=list(range(slot, GRAVEYARD_CAPTURE_CAPACITY)),
            cell_size_mm=p.cell_size_mm, cell_size_x_mm=p.effective_cell_size_x_mm,
            cell_size_y_mm=p.effective_cell_size_y_mm, origin_x_mm=p.board_origin_x_mm,
            origin_y_mm=p.board_origin_y_mm, board_color=p.board_color,
            board_z_row1_mm=p.effective_z_grab_height,
            board_z_delta_rank8_mm=p.board_z_delta_rank8_mm,
            graveyard_z_mm=p.graveyard_z_mm, graveyard_first_x_mm=p.graveyard_first_x_mm,
            graveyard_step_x_mm=p.graveyard_step_x_mm, graveyard_columns=p.graveyard_columns,
            graveyard_rows=p.graveyard_rows, graveyard_side=p.graveyard_side,
            board_border_y_mm=p.board_border_y_mm, graveyard_gap_y_mm=p.graveyard_gap_y_mm,
            graveyard_step_y_mm=p.graveyard_step_y_mm, graveyard_piece_radius_mm=p.graveyard_piece_radius_mm,
            graveyard_row_y_mm=(p.graveyard_row1_y_mm,p.graveyard_row2_y_mm,p.graveyard_row3_y_mm),
            fork_approach_mm=p.fork_approach_mm, fork_release_retreat_y_mm=p.fork_release_retreat_y_mm,
            x_min_mm=p.motion_x_min_mm, x_max_mm=p.motion_x_max_mm,
            y_min_mm=p.motion_y_min_mm, y_max_mm=p.motion_y_max_mm,
            promotion_piece=promotion_piece, promotion_reserve_slot=reserve)
        # Reuse the exact teammate transfer algorithm with a no-op transport:
        # check every approach, retraction, height and final camera park before
        # any physical command is sent (also on multi-transfer captures/castling).
        preview = KlipperPrinter(p)
        preview.send_gcode = lambda *a, **kw: None
        for i, cmd in enumerate(cmds):
            preview.execute_transfer(cmd["waypoints"], park_after=i==len(cmds)-1)
    except (KlipperPathUnavailable, RuntimeError) as exc:
        raise PathUnavailable(str(exc)) from exc
    return cmds, len(actions["removals"])


def reserve_klipper_inventory(inventory, board, move, commands):
    # Persist slots before dispatch. Never reuse an uncertain capture or reserve.
    removals = iter(make_event(board,move,'robot')['atomic_actions']['removals'])
    for cmd in commands:
        if cmd['action']=='capture':
            piece = board.piece_at(chess.parse_square(next(removals)['at']))
            inventory[cmd['waypoints'][-1]['slot']] = piece.symbol()
        elif cmd['action']=='promotion_pawn':
            inventory[cmd['waypoints'][-1]['slot']] = board.piece_at(move.from_square).symbol()


class RobotBridge:
    def __init__(self, mode='off', settings=None, factory=None):
        if mode not in ('off','dry-run','serial','klipper'):
            raise ValueError("VISION_PRINTER_MODE: off, dry-run, serial o klipper")
        self.mode=mode;self.settings=settings;self.factory=factory or (KlipperPrinter if mode=='klipper' else CalibratedMarlin);self.inventory={}
        self.armed=False;self.printer=None;self.future=None;self.note=''
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='vision-printer') if mode!='off' else None
        if mode!='off' and settings is None:raise ValueError("Falta perfil de impresora calibrado")
        if mode=='serial' and (not settings.serial_calibrated or settings.actuator_type!='static_fork' or not settings.printer_port or not isinstance(settings.printer_baud,int) or settings.printer_baud<=0):
            raise ValueError('Configura perfil serial calibrado, horquilla pasiva, puerto y baudrate reales')

        if mode=='klipper' and (not settings.motion_calibrated or not settings.printer_enabled
                                or settings.actuator_type!='static_fork'):
            raise ValueError("Activa solo el montaje Klipper/horquilla calibrado")

    @property
    def real(self):
        return self.mode in ('serial','klipper')

    @classmethod
    def from_env(cls):
        mode=os.getenv('VISION_PRINTER_MODE','off')
        if mode=='off':return cls()
        if mode=='klipper':return cls(mode,klipper_settings(os.getenv('VISION_KLIPPER_ENV') or str(Path(ROOT)/'calibracion_pinza.env')))
        return cls(mode,profile(json.loads(Path(os.environ['VISION_PRINTER_PROFILE']).read_text(encoding='utf-8'))))

    def arm(self):
        if self.mode=='off' or self.armed or self.future is not None:
            raise ValueError("Impresora no disponible para armar")
        def home():
            if self.real:
                if self.printer is None:self.printer=self.factory(self.settings)
                if self.mode=='klipper':
                    # Read only; the teammate forbids automatic homing.
                    self.printer.verify_homed_axes()
                else:self.printer.home()
            return 'home'
        self.future=self.executor.submit(home)

    def plan(self,board,move,slot):
        if self.mode=='klipper':
            return plan_klipper(self.settings,board,move,slot,self.inventory)
        if move.promotion:
            raise PathUnavailable("Coronacion: sustituye la pieza manualmente")
        p=self.settings
        actions=make_event(board,move,'robot')['atomic_actions']
        occupied={chess.square_name(s) for s in board.piece_map()}
        cmds=plan_actions(actions,occupied,allow_offboard=p.allow_offboard,next_capture_slot=slot,
                          overhead=True,cell_size_mm=p.cell_size_mm,origin_x_mm=p.origin_x_mm,
                          origin_y_mm=p.origin_y_mm,board_color=p.board_color)
        # Validate ALL transfers (including the fork's lateral approach/release)
        # before dispatching the first command: no partial out-of-bounds execution.
        for cmd in cmds:
            for w in cmd['waypoints']:
                x=w['x_mm']-p.tool_offset_x;y=w['y_mm']-p.tool_offset_y
                check_xy(p,x,y)
                if p.actuator_type=='static_fork':check_xy(p,x-p.fork_slide_x_mm,y-p.fork_slide_y_mm)
        return cmds, len(actions['removals'])

    def reserve(self,board,move,commands):
        if self.mode=='klipper':
            reserve_klipper_inventory(self.inventory,board,move,commands)

    def start(self,commands):
        if not self.armed or self.future is not None:
            raise ValueError("Impresora no armada o ocupada")
        if not commands:raise ValueError("Plan de movimiento vacio")
        def execute():
            if self.real:
                for i,cmd in enumerate(commands):
                    if self.mode=='klipper':self.printer.verify_homed_axes()
                    self.printer.execute_transfer(cmd['waypoints'],park_after=i==len(commands)-1)
            return 'transfer'
        self.future=self.executor.submit(execute)

    def poll(self):
        if self.future is None or not self.future.done():return None
        f=self.future;self.future=None
        result=f.result()
        if result=='home':self.armed=True
        return result

    def disarm(self):
        if self.future is not None:raise ValueError("Espera el fin del trabajo; usa parada fisica si es necesario")
        self.armed=False

    def close(self):
        if self.executor:
            # Stop accepting new work, wait for the in-flight task, then close serial.
            self.executor.shutdown(wait=True,cancel_futures=True)
        if self.printer:self.printer.close()
