"""Optional local Marlin bridge. The vision referee is the only chess authority.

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


class RobotBridge:
    def __init__(self, mode='off', settings=None, factory=CalibratedMarlin):
        if mode not in ('off','dry-run','serial'):
            raise ValueError("VISION_PRINTER_MODE: off, dry-run o serial")
        self.mode=mode;self.settings=settings;self.factory=factory
        self.armed=False;self.printer=None;self.future=None;self.note=''
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='vision-marlin') if mode!='off' else None
        if mode!='off' and settings is None:raise ValueError("Falta perfil de impresora calibrado")
        if mode=='serial' and (not settings.serial_calibrated or settings.actuator_type!='static_fork' or not settings.printer_port or not isinstance(settings.printer_baud,int) or settings.printer_baud<=0):
            raise ValueError('Configura perfil serial calibrado, horquilla pasiva, puerto y baudrate reales')

    @classmethod
    def from_env(cls):
        mode=os.getenv('VISION_PRINTER_MODE','off')
        if mode=='off':return cls()
        return cls(mode,profile(json.loads(Path(os.environ['VISION_PRINTER_PROFILE']).read_text(encoding='utf-8'))))

    def arm(self):
        if self.mode=='off' or self.armed or self.future is not None:
            raise ValueError("Impresora no disponible para armar")
        def home():
            if self.mode=='serial':
                if self.printer is None:self.printer=self.factory(self.settings)
                self.printer.home()
            return 'home'
        self.future=self.executor.submit(home)

    def plan(self,board,move,slot):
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

    def start(self,commands):
        if not self.armed or self.future is not None:
            raise ValueError("Impresora no armada o ocupada")
        if not commands:raise ValueError("Plan de movimiento vacio")
        def execute():
            if self.mode=='serial':
                for i,cmd in enumerate(commands):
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
