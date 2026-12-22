"""Klipper/Moonraker driver and interchangeable overhead actuator."""
from __future__ import annotations
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import time
from typing import Callable
import urllib.error
import urllib.request

from server_python.config import Settings, derive_settings_from_a1

LOG = logging.getLogger(__name__)

BED_MIN_MM = 0.0
BED_MAX_X_MM = 218.0
BED_MAX_Y_MM = 300.0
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
    """Pinza accionada por servomotor con el comando M280 de Klipper."""

    def __init__(self, printer: "KlipperPrinter", servo_index: int = 0,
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
    """Electroimán superior conectado a una salida auxiliar de Klipper."""

    def __init__(self, printer: "KlipperPrinter", pwm_power: int = 255, settle_sec: float = 0.2):
        self.printer = printer
        self.pwm_power = pwm_power
        self.settle_sec = settle_sec

    def grab(self) -> None:
        self.printer.send_gcode(f"M106 S{self.pwm_power}")
        time.sleep(self.settle_sec)

    def release(self) -> None:
        self.printer.send_gcode("M107")
        time.sleep(self.settle_sec)


class KlipperPrinter:
    """Send G-code to Klipper through Moonraker's local HTTP API."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.moonraker_url = settings.moonraker_url.rstrip("/")

        if settings.actuator_type == "static_fork":
            self.actuator: BaseActuator = StaticForkActuator()
        elif settings.actuator_type == "magnet":
            self.actuator: BaseActuator = OverheadMagnet(self)
        else:
            self.actuator = ServoGripper(self)

    def close(self) -> None:
        pass

    def _request_json(self, path: str, method: str, payload: dict | None = None,
                      timeout_sec: float = 30.0) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if payload is None else {"Content-Type": "application/json"}
        request = urllib.request.Request(
            f"{self.moonraker_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_sec) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise PrinterError(f"Moonraker rejected {method} {path} (HTTP {exc.code}): {detail}") from exc
        except urllib.error.URLError as exc:
            raise PrinterError(f"Cannot reach Moonraker at {self.moonraker_url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise PrinterError(f"Timeout waiting for Moonraker {method} {path}") from exc
        try:
            result = json.loads(body)
        except json.JSONDecodeError as exc:
            raise PrinterError("Moonraker returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise PrinterError("Moonraker returned an unexpected JSON response")
        if result.get("error"):
            raise PrinterError(f"Moonraker error on {method} {path}: {result['error']}")
        return result

    def send_gcode(self, cmd: str, timeout_sec: float = 30.0) -> None:
        clean = cmd.strip()
        if clean:
            self._request_json(
                "/printer/gcode/script", "POST", {"script": clean}, timeout_sec
            )

    def verify_homed_axes(self) -> None:
        result = self._request_json("/printer/objects/query?toolhead", "GET", timeout_sec=5.0)
        data = result.get("result")
        status = data.get("status") if isinstance(data, dict) else None
        toolhead = status.get("toolhead") if isinstance(status, dict) else None
        if not isinstance(toolhead, dict):
            raise PrinterError("Moonraker response did not include Klipper toolhead status")
        homed_axes = toolhead.get("homed_axes")
        if not isinstance(homed_axes, str) or not set("xyz").issubset(homed_axes):
            raise PrinterError(
                "Klipper has lost its X/Y/Z homing references, possibly after entering standby "
                "due to idle_timeout. Increase the timeout in the [idle_timeout] section of "
                "printer.cfg, then home the axes manually before motion."
            )

    def get_toolhead_position(self) -> tuple[float, float, float]:
        """Return the current tool position in board coordinates from Klipper."""
        result = self._request_json("/printer/objects/query?toolhead", "GET", timeout_sec=5.0)
        data = result.get("result")
        status = data.get("status") if isinstance(data, dict) else None
        toolhead = status.get("toolhead") if isinstance(status, dict) else None
        pos = toolhead.get("position") if isinstance(toolhead, dict) else None
        if not isinstance(pos, list) or len(pos) < 3:
            raise PrinterError("Moonraker response did not include Klipper toolhead position")
        board_x = float(pos[0]) + self.settings.tool_offset_x
        board_y = float(pos[1]) + self.settings.tool_offset_y
        board_z = float(pos[2]) - self.settings.tool_offset_z_mm
        return round(board_x, 2), round(board_y, 2), round(board_z, 2)

    def apply_a1_anchor(self, a1_x_mm: float, a1_y_mm: float, a1_z_mm: float) -> Settings:
        """Compute and validate all runtime geometry from the A1 rook neck pose."""
        try:
            anchored = derive_settings_from_a1(self.settings, a1_x_mm, a1_y_mm, a1_z_mm)
        except ValueError as exc:
            raise PrinterError(str(exc)) from exc
        prev = self.settings
        self.settings = anchored
        try:
            self._machine_z_target(anchored.effective_z_grab_height)
            self._machine_z_target(anchored.z_travel_safe)
            self._machine_z_target(anchored.vision_park_z_mm)
            self._machine_xy_target(a1_x_mm, a1_y_mm)
            self._machine_xy_target(a1_x_mm, a1_y_mm - anchored.fork_release_retreat_y_mm)
            self._machine_xy_target(anchored.park_x_mm, anchored.vision_park_y_mm)
        except Exception:
            self.settings = prev
            raise
        return anchored

    def release_a1_and_park(
        self,
        a1_x_mm: float,
        a1_y_mm: float,
        a1_z_mm: float,
        *,
        set_kinematic_position: bool = False,
    ) -> Settings:
        """Anchor geometry at A1, slide off half a square, lift, and park high/center/max-Y."""
        anchored = self.apply_a1_anchor(a1_x_mm, a1_y_mm, a1_z_mm)
        machine_x, machine_y = self._machine_xy_target(a1_x_mm, a1_y_mm)
        machine_z = self._machine_z_target(a1_z_mm)
        retreat_y = a1_y_mm - anchored.fork_release_retreat_y_mm
        if set_kinematic_position:
            self.send_gcode("BED_MESH_CLEAR")
            self.send_gcode("SET_GCODE_OFFSET Z=0")
            self.send_gcode("G90")
            self.send_gcode(
                f"SET_KINEMATIC_POSITION X={machine_x:.2f} Y={machine_y:.2f} Z={machine_z:.2f}"
            )
        self.send_gcode("G21")
        self.send_gcode("G90")
        release_feed = (
            anchored.fork_xy_release_feedrate
            if anchored.actuator_type == "static_fork"
            else anchored.xy_feedrate
        )
        lift_feed = (
            anchored.fork_z_up_empty_feedrate
            if anchored.actuator_type == "static_fork"
            else anchored.z_feedrate
        )
        travel_feed = (
            anchored.fork_xy_travel_feedrate
            if anchored.actuator_type == "static_fork"
            else anchored.xy_feedrate
        )
        self.move_xy_board(a1_x_mm, retreat_y, release_feed)
        self.move_z(anchored.vision_park_z_mm, lift_feed)
        self.move_xy_board(anchored.park_x_mm, anchored.vision_park_y_mm, travel_feed)
        return anchored

    def home(self) -> None:
        raise PrinterError(
            "Automatic homing is disabled: establish safe Klipper X/Y/Z coordinates manually before motion"
        )

    def _machine_z_target(self, z_mm: float) -> float:
        machine_z = z_mm + self.settings.tool_offset_z_mm
        z_min = getattr(self.settings, "motion_z_min_mm", 0.0)
        z_max = getattr(self.settings, "motion_z_max_mm", Z_MAX_MM)
        if not (z_min <= machine_z <= z_max):
            raise PrinterError(
                f"Z target {machine_z} mm is outside safe Z bounds "
                f"[{z_min:.1f}, {z_max:.1f}] after tool offset"
            )
        return machine_z

    def move_z(self, z_mm: float, feedrate: int | None = None) -> None:
        machine_z = self._machine_z_target(z_mm)
        z_feedrate = self.settings.z_feedrate if feedrate is None else feedrate
        self.send_gcode(f"G1 Z{machine_z:.2f} F{z_feedrate}")
        self.send_gcode("M400")

    def _machine_xy_target(self, board_x_mm: float, board_y_mm: float) -> tuple[float, float]:
        target_x = board_x_mm - self.settings.tool_offset_x
        target_y = board_y_mm - self.settings.tool_offset_y
        x_min = getattr(self.settings, "motion_x_min_mm", BED_MIN_MM)
        x_max = getattr(self.settings, "motion_x_max_mm", BED_MAX_X_MM)
        y_min = getattr(self.settings, "motion_y_min_mm", BED_MIN_MM)
        y_max = getattr(self.settings, "motion_y_max_mm", BED_MAX_Y_MM)
        if not (x_min <= target_x <= x_max and y_min <= target_y <= y_max):
            raise PrinterError(
                f"Target ({target_x:.1f}, {target_y:.1f}) mm exceeds safe XY range "
                f"X=[{x_min:.0f},{x_max:.0f}], Y=[{y_min:.0f},{y_max:.0f}]"
            )
        return target_x, target_y

    def move_xy_board(self, board_x_mm: float, board_y_mm: float,
                      feedrate: int | None = None) -> None:
        """Move the tool point, checking the carriage position after configured offsets."""
        target_x, target_y = self._machine_xy_target(board_x_mm, board_y_mm)
        xy_feedrate = self.settings.xy_feedrate if feedrate is None else feedrate
        self.send_gcode(f"G1 X{target_x:.2f} Y{target_y:.2f} F{xy_feedrate}")
        self.send_gcode("M400")

    def park(self) -> None:
        """Park at the center of the safe X travel, away from the Z brackets."""
        self.move_z(self.settings.z_travel_safe)
        park_feedrate = (
            self.settings.fork_xy_travel_feedrate
            if self.settings.actuator_type == "static_fork"
            else self.settings.xy_feedrate
        )
        self.move_xy_board(self.settings.park_x_mm, self.settings.park_y_mm, park_feedrate)

    def park_for_vision(self, *, move_z_first: bool = True) -> None:
        """Raise the tool before moving the board to the camera-clear position."""
        self._machine_z_target(self.settings.vision_park_z_mm)
        self._machine_xy_target(
            self.settings.park_x_mm,
            self.settings.vision_park_y_mm,
        )
        if move_z_first:
            self.move_z(
                self.settings.vision_park_z_mm,
                self.settings.fork_z_up_empty_feedrate,
            )
        park_feedrate = (
            self.settings.fork_xy_travel_feedrate
            if self.settings.actuator_type == "static_fork"
            else self.settings.xy_feedrate
        )
        self.move_xy_board(
            self.settings.park_x_mm,
            self.settings.vision_park_y_mm,
            park_feedrate,
        )

    def execute_transfer(self, waypoints: list[dict], park_after: bool = True) -> None:
        """Transfer with the configured actuator; static fork enters/exits one cell."""
        self.validate_transfer(waypoints)
        origin = waypoints[0]
        dest = waypoints[-1]

        if self.settings.actuator_type == "static_fork":
            ox = float(origin["x_mm"])
            oy = float(origin["y_mm"])
            dx = float(dest["x_mm"])
            dy = float(dest["y_mm"])
            approach = float(origin.get("approach_mm", getattr(
                self.settings, "fork_approach_mm", self.settings.cell_size_mm)))
            retreat = float(dest.get("retreat_mm", self.settings.fork_release_retreat_y_mm))
            approach_direction_y = origin.get("approach_direction_y", -1)
            retreat_direction_y = dest.get("retreat_direction_y", -1)
            origin_z = float(origin.get("z_mm", self.settings.effective_z_grab_height))
            dest_z = float(dest.get("z_mm", self.settings.effective_z_grab_height))
            lift_z = max(self.settings.z_travel_safe, origin_z + self.settings.z_lift_after_pick_mm)
            self.send_gcode("G21")
            self.send_gcode("G90")
            self.move_z(self.settings.z_travel_safe, self.settings.fork_z_up_empty_feedrate)
            self.move_xy_board(ox, oy + approach_direction_y * approach, self.settings.fork_xy_travel_feedrate)
            self.move_z(origin_z, self.settings.fork_z_down_feedrate)
            self.move_xy_board(ox, oy, self.settings.fork_xy_approach_feedrate)
            self.move_z(lift_z, self.settings.fork_z_up_piece_feedrate)
            self.move_xy_board(dx, dy, self.settings.fork_xy_travel_feedrate)
            self.move_z(dest_z, self.settings.fork_z_down_feedrate)
            self.move_xy_board(dx, dy + retreat_direction_y * retreat, self.settings.fork_xy_release_feedrate)
            self.move_z(self.settings.z_travel_safe, self.settings.fork_z_up_empty_feedrate)
        else:
            ox, oy = float(origin["x_mm"]), float(origin["y_mm"])
            dx, dy = float(dest["x_mm"]), float(dest["y_mm"])
            self.send_gcode("G21")
            self.send_gcode("G90")
            self.actuator.release()
            self.move_z(self.settings.z_travel_safe)
            self.move_xy_board(ox, oy)
            self.move_z(self.settings.effective_z_grab_height)
            self.actuator.grab()
            self.move_z(self.settings.z_travel_safe)
            self.move_xy_board(dx, dy)
            self.move_z(self.settings.effective_z_grab_height)
            self.actuator.release()
            self.move_z(self.settings.z_travel_safe)

        if park_after:
            already_at_park_z = (
                self.settings.actuator_type == "static_fork"
                and self.settings.vision_park_z_mm == self.settings.z_travel_safe
            )
            self.park_for_vision(move_z_first=not already_at_park_z)

    def validate_transfer(self, waypoints: list[dict]) -> None:
        """Validate every coordinate a transfer can reach without emitting G-code."""
        if len(waypoints) < 2:
            raise PrinterError("Transfer requires at least origin and destination waypoints")
        origin = waypoints[0]
        dest = waypoints[-1]
        if self.settings.actuator_type == "static_fork":
            ox = float(origin["x_mm"])
            oy = float(origin["y_mm"])
            dx = float(dest["x_mm"])
            dy = float(dest["y_mm"])
            approach = float(origin.get(
                "approach_mm",
                getattr(self.settings, "fork_approach_mm", self.settings.cell_size_mm),
            ))
            retreat = float(dest.get("retreat_mm", self.settings.fork_release_retreat_y_mm))
            approach_direction_y = origin.get("approach_direction_y", -1)
            retreat_direction_y = dest.get("retreat_direction_y", -1)
            origin_z = float(origin.get("z_mm", self.settings.effective_z_grab_height))
            dest_z = float(dest.get("z_mm", self.settings.effective_z_grab_height))
            lift_z = max(
                self.settings.z_travel_safe,
                origin_z + self.settings.z_lift_after_pick_mm,
            )
            if not self.settings.cell_size_mm > 0:
                raise PrinterError("Fork approach requires a positive cell size")
            if (not approach > 0 or not retreat > 0
                    or type(approach_direction_y) is not int
                    or type(retreat_direction_y) is not int
                    or approach_direction_y not in {-1, 1}
                    or retreat_direction_y not in {-1, 1}):
                raise PrinterError(
                    "Fork approach/release distances must be positive and directions must be -1 or 1"
                )
            for z_mm in (self.settings.z_travel_safe, origin_z, dest_z, lift_z):
                self._machine_z_target(z_mm)
            for x_mm, y_mm in (
                (ox, oy + approach_direction_y * approach),
                (ox, oy),
                (dx, dy),
                (dx, dy + retreat_direction_y * retreat),
            ):
                self._machine_xy_target(x_mm, y_mm)

        else:
            ox = float(origin["x_mm"])
            oy = float(origin["y_mm"])
            dx = float(dest["x_mm"])
            dy = float(dest["y_mm"])
            self._machine_z_target(self.settings.z_travel_safe)
            self._machine_z_target(self.settings.effective_z_grab_height)
            self._machine_xy_target(ox, oy)
            self._machine_xy_target(dx, dy)
    def preflight_reset_transfers(self, transfers: list[dict]) -> None:
        """Fail the whole reset before its first command, including final park."""
        for transfer in transfers:
            if transfer.get("type") != "transfer":
                raise PrinterError("Invalid physical board reset transfer")
            self.validate_transfer(transfer.get("waypoints", []))
        self._machine_z_target(self.settings.vision_park_z_mm)
        self._machine_xy_target(self.settings.park_x_mm, self.settings.vision_park_y_mm)

    def reset_board_physically(self, transfers: list[dict]) -> None:
        """Execute a collision-free board reset plan and finish at the reset park."""
        self.preflight_reset_transfers(transfers)
        self.send_gcode("G21")
        self.send_gcode("G90")
        for transfer in transfers:
            self.execute_transfer(transfer.get("waypoints", []), park_after=False)

        self.move_z(
            self.settings.vision_park_z_mm,
            self.settings.fork_z_up_empty_feedrate
            if self.settings.actuator_type == "static_fork" else None,
        )
        self.move_xy_board(
            self.settings.park_x_mm,
            self.settings.vision_park_y_mm,
            self.settings.fork_xy_travel_feedrate
            if self.settings.actuator_type == "static_fork"
            else self.settings.xy_feedrate,
        )


MarlinPrinter = KlipperPrinter


class PrinterMotorWorker:
    """Bridge between GameSession's internal MQTT topics and Klipper."""

    def __init__(self, settings: Settings, status_publish: Callable[[dict], None]):
        self.settings = settings
        self.status_publish = status_publish
        self.printer = KlipperPrinter(settings)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klipper-worker")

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
            elif cmd_type == "anchor_a1":
                if not self.settings.motion_calibrated:
                    raise PrinterError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")
                set_kinematic = bool(cmd.get("set_kinematic_position", False))
                release_and_park = bool(cmd.get("release_and_park", True))
                if not set_kinematic:
                    self.printer.verify_homed_axes()
                if all(k in cmd and cmd[k] is not None for k in ("x_mm", "y_mm", "z_mm")):
                    a1_x = float(cmd["x_mm"])
                    a1_y = float(cmd["y_mm"])
                    a1_z = float(cmd["z_mm"])
                else:
                    a1_x, a1_y, a1_z = self.printer.get_toolhead_position()
                if release_and_park:
                    self.printer.release_a1_and_park(
                        a1_x, a1_y, a1_z, set_kinematic_position=set_kinematic
                    )
                else:
                    self.printer.apply_a1_anchor(a1_x, a1_y, a1_z)
            elif cmd_type == "transfer":
                if not self.settings.motion_calibrated:
                    raise PrinterError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")
                self.printer.verify_homed_axes()
                if isinstance(cmd.get("park_after"), bool):
                    park_after = cmd["park_after"]
                else:
                    park_after = cmd.get("action") not in {"capture", "promotion_reserve"}
                self.printer.execute_transfer(cmd.get("waypoints", []), park_after=park_after)
            elif cmd_type == "reset_board":
                if not self.settings.motion_calibrated:
                    raise PrinterError("Physical motion is disabled until MAGIC_MOTION_CALIBRATED=1")
                self.printer.verify_homed_axes()
                transfers = cmd.get("transfers")
                if not isinstance(transfers, list):
                    raise PrinterError("Physical board reset requires a transfer list")
                self.printer.reset_board_physically(transfers)
            else:
                raise PrinterError(f"Unsupported motor command type: {cmd_type}")
            self.status_publish({"command_id": command_id, "state": "completed"})
        except Exception as exc:
            LOG.exception("Klipper command failed: %s", cmd_type)
            self.status_publish({"command_id": command_id, "state": "error", "detail": str(exc)})

    def stop(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.printer.close()
