"""USB Serial Marlin driver and interchangeable overhead actuator (Gripper / Magnet)."""
from __future__ import annotations
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import time
from typing import Callable

try:
    import serial
except ImportError:  # Permite importar el módulo en tests sin pyserial instalado
    serial = None

from server_python.config import Settings

LOG = logging.getLogger(__name__)

BED_MIN_MM = 0.0
BED_MAX_MM = 300.0
Z_MAX_MM = 380.0


class PrinterError(RuntimeError):
    pass


class BaseActuator(ABC):
    """Interfaz común para pinza superior o electroimán superior."""

    @abstractmethod
    def grab(self) -> None:
        pass

    @abstractmethod
    def release(self) -> None:
        pass


class StaticForkActuator(BaseActuator):
    def grab(self) -> None:
        pass

    def release(self) -> None:
        pass


class ServoGripper(BaseActuator):
    """Pinza accionada por servomotor (comando M280 de Marlin o callback MQTT/GPIO)."""

    def __init__(self, printer: "MarlinPrinter", servo_index: int = 0,
                 open_angle: int = 110, closed_angle: int = 25, settle_sec: float = 0.35):
        self.printer = printer
        self.servo_index = servo_index
        self.open_angle = open_angle
        self.closed_angle = closed_angle
        self.settle_sec = settle_sec

    def grab(self) -> None:
        self.printer.send_gcode(f"M280 P{self.servo_index} S{self.closed_angle}")
        time.sleep(self.settle_sec)

    def release(self) -> None:
        self.printer.send_gcode(f"M280 P{self.servo_index} S{self.open_angle}")
        time.sleep(self.settle_sec)


class OverheadMagnet(BaseActuator):
    """Electroimán superior conectado a salida auxiliar/ventilador de Marlin (M106/M107)."""

    def __init__(self, printer: "MarlinPrinter", pwm_power: int = 255, settle_sec: float = 0.2):
        self.printer = printer
        self.pwm_power = pwm_power
        self.settle_sec = settle_sec

    def grab(self) -> None:
        self.printer.send_gcode(f"M106 S{self.pwm_power}")
        time.sleep(self.settle_sec)

    def release(self) -> None:
        self.printer.send_gcode("M107")
        time.sleep(self.settle_sec)


class MarlinPrinter:
    """Controlador G-Code sobre USB Serial para la Artillery Sidewinder X2 (300x300 mm)."""

    def __init__(self, settings: Settings):
        if serial is None:
            raise PrinterError("pyserial no está instalado; ejecuta 'pip install pyserial'")
        self.settings = settings
        self._serial_lock = threading.Lock()
        self.ser = serial.Serial(settings.printer_port, settings.printer_baud, timeout=3.0)
        time.sleep(2.0)  # Esperar reinicio de la placa tras abrir puerto serie
        self._flush_startup()

        if settings.actuator_type == "static_fork":
            self.actuator: BaseActuator = StaticForkActuator()
        elif settings.actuator_type == "magnet":
            self.actuator: BaseActuator = OverheadMagnet(self)
        else:
            self.actuator = ServoGripper(self)

    def _flush_startup(self) -> None:
        with self._serial_lock:
            while self.ser.in_waiting:
                self.ser.readline()

    def close(self) -> None:
        with self._serial_lock:
            if self.ser and self.ser.is_open:
                self.ser.close()

    def send_gcode(self, cmd: str, timeout_sec: float = 30.0) -> None:
        clean = cmd.strip()
        if not clean:
            return
        with self._serial_lock:
            self.ser.write(f"{clean}\n".encode("utf-8"))
            deadline = time.monotonic() + timeout_sec
            while time.monotonic() < deadline:
                raw = self.ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw:
                    continue
                if raw.startswith("Error:") or "M999" in raw or "Printer halted" in raw:
                    raise PrinterError(f"Marlin error on '{clean}': {raw}")
                if raw == "ok" or raw.startswith("ok "):
                    return
            raise PrinterError(f"Timeout waiting for Marlin 'ok' on '{clean}'")

    def home(self) -> None:
        """Auto-home inicial, límites suaves y subida a altura segura Z."""
        self.send_gcode("G21")  # Milímetros
        self.send_gcode("G90")  # Coordenadas absolutas
        self.send_gcode("M204 P250 T250")  # Aceleración suave para no volcar piezas
        self.send_gcode("G28", timeout_sec=60.0)
        self.move_z(self.settings.z_travel_safe)
        self.actuator.release()

    def move_z(self, z_mm: float) -> None:
        if not (0.0 <= z_mm <= Z_MAX_MM):
            raise PrinterError(f"Z target {z_mm} mm out of safe bounds")
        self.send_gcode(f"G1 Z{z_mm:.2f} F{self.settings.z_feedrate}")
        self.send_gcode("M400")

    def move_xy_board(self, board_x_mm: float, board_y_mm: float) -> None:
        """Mueve el cabezal compensando el offset físico de la pinza/imán."""
        target_x = board_x_mm - self.settings.tool_offset_x
        target_y = board_y_mm - self.settings.tool_offset_y
        if not (BED_MIN_MM <= target_x <= BED_MAX_MM and BED_MIN_MM <= target_y <= BED_MAX_MM):
            raise PrinterError(
                f"Target ({target_x:.1f}, {target_y:.1f}) mm exceeds 300x300 bed after tool offset"
            )
        self.send_gcode(f"G1 X{target_x:.2f} Y{target_y:.2f} F{self.settings.xy_feedrate}")
        self.send_gcode("M400")

    def park(self) -> None:
        """Aparta el cabezal a la esquina trasera derecha para despejar el tablero."""
        self.move_z(self.settings.z_travel_safe)
        self.send_gcode(f"G1 X290.00 Y290.00 F{self.settings.xy_feedrate}")
        self.send_gcode("M400")

    def execute_transfer(self, waypoints: list[dict], park_after: bool = True) -> None:
        """Recoge la pieza en waypoints[0] y la deposita en waypoints[-1] por arriba."""
        if len(waypoints) < 2:
            raise PrinterError("Transfer requires at least origin and destination waypoints")
        origin = waypoints[0]
        dest = waypoints[-1]

        if self.settings.actuator_type == "static_fork":
            ox = float(origin["x_mm"])
            oy = float(origin["y_mm"])
            dx = float(dest["x_mm"])
            dy = float(dest["y_mm"])
            sx = self.settings.fork_slide_x_mm
            sy = self.settings.fork_slide_y_mm

            self.move_z(self.settings.z_travel_safe)
            self.move_xy_board(ox - sx, oy - sy)
            self.move_z(self.settings.z_grab_height)
            self.move_xy_board(ox, oy)
            self.move_z(self.settings.z_travel_safe)

            self.move_xy_board(dx, dy)
            self.move_z(self.settings.z_grab_height)
            self.move_xy_board(dx - sx, dy - sy)
            self.move_z(self.settings.z_travel_safe)
        else:
            self.actuator.release()
            self.move_z(self.settings.z_travel_safe)
            self.move_xy_board(float(origin["x_mm"]), float(origin["y_mm"]))
            self.move_z(self.settings.z_grab_height)
            self.actuator.grab()
            self.move_z(self.settings.z_travel_safe)

            self.move_xy_board(float(dest["x_mm"]), float(dest["y_mm"]))
            self.move_z(self.settings.z_grab_height)
            self.actuator.release()
            self.move_z(self.settings.z_travel_safe)

        if park_after:
            self.park()


class PrinterMotorWorker:
    """Puente entre los topics MQTT internos de GameSession y MarlinPrinter."""

    def __init__(self, settings: Settings, status_publish: Callable[[dict], None]):
        self.settings = settings
        self.status_publish = status_publish
        self.printer = MarlinPrinter(settings)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="marlin-worker")

    def handle_command(self, cmd: dict) -> None:
        if cmd.get("event_type") != "motor_command":
            return
        command_id = cmd.get("command_id", "")
        cmd_type = cmd.get("type")
        self.status_publish({"command_id": command_id, "state": "accepted"})
        self._executor.submit(self._run_command, command_id, cmd_type, cmd)

    def _run_command(self, command_id: str, cmd_type: str | None, cmd: dict) -> None:
        try:
            if cmd_type == "home":
                self.printer.home()
            elif cmd_type == "transfer":
                is_capture = cmd.get("action") == "capture"
                self.printer.execute_transfer(cmd.get("waypoints", []), park_after=not is_capture)
            else:
                raise PrinterError(f"Unsupported motor command type: {cmd_type}")
            self.status_publish({"command_id": command_id, "state": "completed"})
        except Exception as exc:
            LOG.exception("Marlin command failed: %s", cmd_type)
            self.status_publish({"command_id": command_id, "state": "error", "detail": str(exc)})

    def stop(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.printer.close()