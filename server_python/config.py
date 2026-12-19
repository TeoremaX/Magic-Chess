"""Environment-driven configuration; never commit real credentials."""
from dataclasses import dataclass
import os


def env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(int(default))).lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    board_id: str = os.getenv("MAGIC_BOARD_ID", "board_01")
    mode: str = os.getenv("MAGIC_MODE", "local")
    board_color: str = os.getenv("MAGIC_BOARD_COLOR", "white")
    game_id: str = os.getenv("MAGIC_GAME_ID", "demo_game")
    mqtt_host: str = os.getenv("MAGIC_MQTT_HOST", "127.0.0.1")
    mqtt_port: int = int(os.getenv("MAGIC_MQTT_PORT", "1883"))
    mqtt_username: str = os.getenv("MAGIC_MQTT_USERNAME", "")
    mqtt_password: str = os.getenv("MAGIC_MQTT_PASSWORD", "")
    mqtt_tls: bool = env_bool("MAGIC_MQTT_TLS", False)
    http_host: str = os.getenv("MAGIC_HTTP_HOST", "127.0.0.1")
    http_port: int = int(os.getenv("MAGIC_HTTP_PORT", "8000"))
    allow_offboard: bool = env_bool("MAGIC_ALLOW_OFFBOARD", True)
    lichess_token: str = os.getenv("MAGIC_LICHESS_TOKEN", "")
    lichess_game_id: str = os.getenv("MAGIC_LICHESS_GAME_ID", "")
    remote_host: str = os.getenv("MAGIC_REMOTE_HOST", "")
    remote_peer_id: str = os.getenv("MAGIC_REMOTE_PEER_ID", "")
    remote_state_file: str = os.getenv("MAGIC_REMOTE_STATE_FILE", "magic_chess_remote_state.json")
    remote_port: int = int(os.getenv("MAGIC_REMOTE_PORT", "8883"))
    remote_username: str = os.getenv("MAGIC_REMOTE_USERNAME", "")
    remote_password: str = os.getenv("MAGIC_REMOTE_PASSWORD", "")
    remote_tls: bool = env_bool("MAGIC_REMOTE_TLS", True)
    storage_file: str = os.getenv("MAGIC_STORAGE_FILE", "magic_chess_state.json")

    # --- Hardware: Artillery Sidewinder X2 (tablero 220x220 mm, casillas 27.5 mm) ---
    hmi_serial_port: str = os.getenv("MAGIC_HMI_SERIAL_PORT", "")
    hmi_serial_baud: int = int(os.getenv("MAGIC_HMI_SERIAL_BAUD", "115200"))
    printer_enabled: bool = env_bool("MAGIC_PRINTER_ENABLED", True)
    moonraker_url: str = os.getenv("MAGIC_MOONRAKER_URL", "http://joel.local")
    motion_calibrated: bool = env_bool("MAGIC_MOTION_CALIBRATED", False)
    cell_size_mm: float = float(os.getenv("MAGIC_CELL_SIZE_MM", "27.5"))
    board_origin_x_mm: float = float(os.getenv("MAGIC_BOARD_ORIGIN_X_MM", "-1.0"))
    board_origin_y_mm: float = float(os.getenv("MAGIC_BOARD_ORIGIN_Y_MM", "18.75"))
    tool_offset_x: float = float(os.getenv("MAGIC_TOOL_OFFSET_X", "0.0"))
    tool_offset_y: float = float(os.getenv("MAGIC_TOOL_OFFSET_Y", "0.0"))
    tool_offset_z_mm: float = float(os.getenv("MAGIC_TOOL_OFFSET_Z_MM", "0.0"))
    z_engage_height: float = float(os.getenv("MAGIC_Z_ENGAGE_HEIGHT", "34.0"))
    z_travel_safe: float = float(os.getenv("MAGIC_Z_TRAVEL_SAFE", "62.0"))
    z_grab_height: float = float(os.getenv("MAGIC_Z_GRAB_HEIGHT", "24.5"))
    z_lift_after_pick_mm: float = float(os.getenv("MAGIC_Z_LIFT_AFTER_PICK_MM", "100.0"))
    promotion_auto_enabled: bool = env_bool("MAGIC_PROMOTION_AUTO", False)
    fork_release_retreat_y_mm: float = float(os.getenv("MAGIC_FORK_RELEASE_RETREAT_Y_MM", "12.0"))
    fork_xy_travel_feedrate: int = int(os.getenv("MAGIC_FORK_XY_TRAVEL_FEEDRATE", "1800"))
    fork_xy_approach_feedrate: int = int(os.getenv("MAGIC_FORK_XY_APPROACH_FEEDRATE", "900"))
    fork_xy_release_feedrate: int = int(os.getenv("MAGIC_FORK_XY_RELEASE_FEEDRATE", "3600"))
    fork_z_feedrate: int = int(os.getenv("MAGIC_FORK_Z_FEEDRATE", "300"))
    xy_feedrate: int = int(os.getenv("MAGIC_XY_FEEDRATE", "3600"))
    z_feedrate: int = int(os.getenv("MAGIC_Z_FEEDRATE", "1200"))
    park_x_mm: float = float(os.getenv("MAGIC_PARK_X_MM", "109.0"))
    park_y_mm: float = float(os.getenv("MAGIC_PARK_Y_MM", "290.0"))
    actuator_type: str = os.getenv("MAGIC_ACTUATOR_TYPE", "static_fork")
      # "static_fork" | "gripper" | "magnet"
    def __post_init__(self):
        if not self.board_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError("MAGIC_BOARD_ID must be alphanumeric with '_' or '-'")
        if self.mode not in {"local", "engine", "remote", "lichess"}:
            raise ValueError("MAGIC_MODE must be local|engine|remote|lichess")
        if self.board_color not in {"white", "black"}:
            raise ValueError("MAGIC_BOARD_COLOR must be white|black")
        if self.cell_size_mm <= 0:
            raise ValueError("MAGIC_CELL_SIZE_MM must be positive")
        if self.z_lift_after_pick_mm <= 0:
            raise ValueError("MAGIC_Z_LIFT_AFTER_PICK_MM must be positive")
        if self.fork_release_retreat_y_mm <= 0:
            raise ValueError("MAGIC_FORK_RELEASE_RETREAT_Y_MM must be positive")
        if self.mode == "remote" and (not self.remote_peer_id or self.remote_peer_id == self.board_id):
            raise ValueError("Remote games require a distinct MAGIC_REMOTE_PEER_ID")
        if self.mode == "lichess" and not (self.lichess_token and self.lichess_game_id):
            raise ValueError("Lichess requires an access token and game ID")
        if self.actuator_type not in {"static_fork", "gripper", "magnet"}:
            raise ValueError("MAGIC_ACTUATOR_TYPE must be 'static_fork', 'gripper', or 'magnet'")