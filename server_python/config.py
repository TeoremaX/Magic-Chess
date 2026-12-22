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

    # --- Hardware: Artillery Sidewinder X2 and static-fork calibration ---
    hmi_serial_port: str = os.getenv("MAGIC_HMI_SERIAL_PORT", "")
    hmi_serial_baud: int = int(os.getenv("MAGIC_HMI_SERIAL_BAUD", "115200"))
    printer_enabled: bool = env_bool("MAGIC_PRINTER_ENABLED", True)
    moonraker_url: str = os.getenv("MAGIC_MOONRAKER_URL", "http://joel.local")
    motion_calibrated: bool = env_bool("MAGIC_MOTION_CALIBRATED", False)
    cell_size_mm: float = float(os.getenv("MAGIC_CELL_SIZE_MM", "27.43"))
    cell_size_x_mm: float | None = float(os.getenv(
        "MAGIC_CELL_SIZE_X_MM",
        os.getenv("MAGIC_CELL_SIZE_MM", "27.428571"),
    ))
    cell_size_y_mm: float | None = float(os.getenv(
        "MAGIC_CELL_SIZE_Y_MM",
        os.getenv("MAGIC_CELL_SIZE_MM", "26.857143"),
    ))
    board_origin_x_mm: float = float(os.getenv("MAGIC_BOARD_ORIGIN_X_MM", "-6.014286"))
    board_origin_y_mm: float = float(os.getenv("MAGIC_BOARD_ORIGIN_Y_MM", "1.571429"))
    board_border_x_mm: float = float(os.getenv("MAGIC_BOARD_BORDER_X_MM", "0.0"))
    board_border_y_mm: float = float(os.getenv("MAGIC_BOARD_BORDER_Y_MM", "0.0"))
    board_z_delta_rank8_mm: float = float(os.getenv("MAGIC_BOARD_Z_DELTA_RANK8_MM", "-4.0"))
    graveyard_z_mm: float | None = (
        float(os.environ["MAGIC_GRAVEYARD_Z_MM"])
        if "MAGIC_GRAVEYARD_Z_MM" in os.environ else 7.5
    )
    tool_offset_x: float = float(os.getenv("MAGIC_TOOL_OFFSET_X", "0.0"))
    tool_offset_y: float = float(os.getenv("MAGIC_TOOL_OFFSET_Y", "0.0"))
    tool_offset_z_mm: float = float(os.getenv("MAGIC_TOOL_OFFSET_Z_MM", "0.0"))
    motion_x_min_mm: float = float(os.getenv("MAGIC_MOTION_X_MIN_MM", "0.0"))
    motion_x_max_mm: float = float(os.getenv("MAGIC_MOTION_X_MAX_MM", "218.0"))
    motion_y_min_mm: float = float(os.getenv("MAGIC_MOTION_Y_MIN_MM", "0.0"))
    motion_y_max_mm: float = float(os.getenv("MAGIC_MOTION_Y_MAX_MM", "300.0"))
    motion_z_min_mm: float = float(os.getenv("MAGIC_MOTION_Z_MIN_MM", "0.0"))
    motion_z_max_mm: float = float(os.getenv("MAGIC_MOTION_Z_MAX_MM", "380.0"))
    board_surface_z_mm: float = float(os.getenv("MAGIC_BOARD_SURFACE_Z_MM", "0.0"))
    neck_engage_height_mm: float = float(os.getenv("MAGIC_NECK_ENGAGE_HEIGHT_MM", "24.5"))
    graveyard_first_x_mm: float = float(os.getenv("MAGIC_GRAVEYARD_FIRST_X_MM", "7.7"))
    graveyard_offset_x_from_a1_mm: float = float(
        os.getenv("MAGIC_GRAVEYARD_OFFSET_X_FROM_A1_MM", "0.0")
    )
    graveyard_step_x_mm: float = float(os.getenv("MAGIC_GRAVEYARD_STEP_X_MM", "18.0"))
    graveyard_step_y_mm: float = float(os.getenv("MAGIC_GRAVEYARD_STEP_Y_MM", "25.0"))
    graveyard_columns: int = int(os.getenv("MAGIC_GRAVEYARD_COLUMNS", "12"))
    graveyard_rows: int = int(os.getenv("MAGIC_GRAVEYARD_ROWS", "3"))
    graveyard_side: str = os.getenv("MAGIC_GRAVEYARD_SIDE", "back").lower()
    graveyard_gap_y_mm: float = float(os.getenv("MAGIC_GRAVEYARD_GAP_Y_MM", "24.571429"))
    graveyard_piece_radius_mm: float = float(os.getenv("MAGIC_GRAVEYARD_PIECE_RADIUS_MM", "7.7"))
    graveyard_row1_y_mm: float = float(os.getenv("MAGIC_GRAVEYARD_ROW1_Y_MM", "241.0"))
    graveyard_row2_y_mm: float = float(os.getenv("MAGIC_GRAVEYARD_ROW2_Y_MM", "272.0"))
    graveyard_row3_y_mm: float = float(os.getenv("MAGIC_GRAVEYARD_ROW3_Y_MM", "297.0"))
    graveyard_row1_offset_y_mm: float = float(
        os.getenv("MAGIC_GRAVEYARD_ROW1_OFFSET_Y_MM", "226.0")
    )
    graveyard_row2_offset_y_mm: float = float(
        os.getenv("MAGIC_GRAVEYARD_ROW2_OFFSET_Y_MM", "257.0")
    )
    graveyard_row3_offset_y_mm: float = float(
        os.getenv("MAGIC_GRAVEYARD_ROW3_OFFSET_Y_MM", "282.0")
    )
    graveyard_z_offset_from_a1_mm: float = float(
        os.getenv("MAGIC_GRAVEYARD_Z_OFFSET_FROM_A1_MM", "-7.0")
    )
    z_engage_height: float = float(os.getenv("MAGIC_Z_ENGAGE_HEIGHT", "34.0"))
    z_travel_safe: float = float(os.getenv("MAGIC_Z_TRAVEL_SAFE", "55.0"))
    z_grab_height: float | None = (
        float(os.environ["MAGIC_Z_GRAB_HEIGHT"])
        if "MAGIC_Z_GRAB_HEIGHT" in os.environ else 15.0
    )
    z_lift_after_pick_mm: float = float(os.getenv("MAGIC_Z_LIFT_AFTER_PICK_MM", "40.0"))
    promotion_auto_enabled: bool = env_bool("MAGIC_PROMOTION_AUTO", False)
    auto_restore_graveyard: bool = env_bool("MAGIC_AUTO_RESTORE_GRAVEYARD", False)
    fork_approach_mm: float = float(os.getenv("MAGIC_FORK_APPROACH_MM", "27.5"))
    fork_release_retreat_y_mm: float = float(os.getenv("MAGIC_FORK_RELEASE_RETREAT_Y_MM", "12.0"))
    fork_xy_travel_feedrate: int = int(os.getenv("MAGIC_FORK_XY_TRAVEL_FEEDRATE", "2400"))
    fork_xy_approach_feedrate: int = int(os.getenv("MAGIC_FORK_XY_APPROACH_FEEDRATE", "750"))
    fork_xy_release_feedrate: int = int(os.getenv("MAGIC_FORK_XY_RELEASE_FEEDRATE", "1200"))
    fork_z_up_piece_feedrate: int = int(os.getenv("MAGIC_FORK_Z_UP_PIECE_FEEDRATE", "600"))
    fork_z_up_empty_feedrate: int = int(os.getenv("MAGIC_FORK_Z_UP_EMPTY_FEEDRATE", "1200"))
    fork_z_down_feedrate: int = int(os.getenv("MAGIC_FORK_Z_DOWN_FEEDRATE", "450"))
    xy_feedrate: int = int(os.getenv("MAGIC_XY_FEEDRATE", "3600"))
    z_feedrate: int = int(os.getenv("MAGIC_Z_FEEDRATE", "1200"))
    park_x_mm: float = float(os.getenv("MAGIC_PARK_X_MM", "109.0"))
    park_y_mm: float = float(os.getenv("MAGIC_PARK_Y_MM", "290.0"))
    vision_park_z_mm: float = float(os.getenv("MAGIC_Z_VISION_PARK", "55.0"))
    vision_park_y_mm: float = float(os.getenv("MAGIC_Y_VISION_PARK", "0.0"))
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
        if (self.cell_size_x_mm is not None and self.cell_size_x_mm <= 0
                or self.cell_size_y_mm is not None and self.cell_size_y_mm <= 0):
            raise ValueError("Axis-specific cell sizes must be positive")
        if self.board_border_x_mm < 0 or self.board_border_y_mm < 0:
            raise ValueError("Board borders cannot be negative")
        if self.graveyard_step_x_mm <= 0 or self.graveyard_step_y_mm <= 0:
            raise ValueError("Graveyard slot spacing must be positive")
        if self.graveyard_columns != 12 or self.graveyard_rows != 3:
            raise ValueError("The calibrated graveyard requires 12 columns and 3 rows")
        if self.graveyard_side not in {"front", "back"}:
            raise ValueError("MAGIC_GRAVEYARD_SIDE must be 'front' or 'back'")
        if self.graveyard_gap_y_mm < 0 or self.graveyard_piece_radius_mm < 0:
            raise ValueError("Graveyard gap and piece radius cannot be negative")
        if (self.graveyard_gap_y_mm < self.graveyard_piece_radius_mm
                or self.graveyard_step_x_mm < 2 * self.graveyard_piece_radius_mm
                or self.graveyard_step_y_mm < 2 * self.graveyard_piece_radius_mm):
            raise ValueError("Graveyard layout must clear the configured piece radius")
        graveyard_row_y = (
            self.graveyard_row1_y_mm,
            self.graveyard_row2_y_mm,
            self.graveyard_row3_y_mm,
        )
        if (not self.motion_y_min_mm <= graveyard_row_y[0] < graveyard_row_y[1] < graveyard_row_y[2]
                <= self.motion_y_max_mm
                or any(
                    later - earlier < 2 * self.graveyard_piece_radius_mm
                    for earlier, later in zip(graveyard_row_y, graveyard_row_y[1:])
                )):
            raise ValueError("Graveyard row centers must be ordered, separated, and within Y travel")
        if not self.motion_x_min_mm < self.motion_x_max_mm:
            raise ValueError("Motion X minimum must be below its maximum")
        if not self.motion_y_min_mm < self.motion_y_max_mm:
            raise ValueError("Motion Y minimum must be below its maximum")
        if not self.motion_z_min_mm < self.motion_z_max_mm:
            raise ValueError("Motion Z minimum must be below its maximum")
        if not (
            self.motion_z_min_mm
            <= self.vision_park_z_mm + self.tool_offset_z_mm
            <= self.motion_z_max_mm
        ):
            raise ValueError("MAGIC_Z_VISION_PARK must be within safe Z travel")
        if not (
            self.motion_x_min_mm
            <= self.park_x_mm - self.tool_offset_x
            <= self.motion_x_max_mm
            and self.motion_y_min_mm
            <= self.vision_park_y_mm - self.tool_offset_y
            <= self.motion_y_max_mm
        ):
            raise ValueError("Vision park X/Y must be within safe XY travel")
        if self.board_surface_z_mm < 0 or self.neck_engage_height_mm <= 0:
            raise ValueError("Board surface Z must be non-negative and neck engagement height positive")
        if self.graveyard_z_mm is not None and self.graveyard_z_mm < 0:
            raise ValueError("Graveyard Z must be non-negative")
        if self.z_grab_height is not None and self.z_grab_height < 0:
            raise ValueError("MAGIC_Z_GRAB_HEIGHT cannot be negative")
        if self.z_lift_after_pick_mm <= 0:
            raise ValueError("MAGIC_Z_LIFT_AFTER_PICK_MM must be positive")
        if self.fork_approach_mm <= 0:
            raise ValueError("MAGIC_FORK_APPROACH_MM must be positive")
        if self.fork_release_retreat_y_mm <= 0:
            raise ValueError("MAGIC_FORK_RELEASE_RETREAT_Y_MM must be positive")
        if any(rate <= 0 for rate in (
            self.fork_xy_travel_feedrate,
            self.fork_xy_approach_feedrate,
            self.fork_xy_release_feedrate,
            self.fork_z_up_piece_feedrate,
            self.fork_z_up_empty_feedrate,
            self.fork_z_down_feedrate,
        )):
            raise ValueError("Fork feedrates must be positive")
        if self.mode == "remote" and (not self.remote_peer_id or self.remote_peer_id == self.board_id):
            raise ValueError("Remote games require a distinct MAGIC_REMOTE_PEER_ID")
        if self.mode == "lichess" and not (self.lichess_token and self.lichess_game_id):
            raise ValueError("Lichess requires an access token and game ID")
        if self.actuator_type not in {"static_fork", "gripper", "magnet"}:
            raise ValueError("MAGIC_ACTUATOR_TYPE must be 'static_fork', 'gripper', or 'magnet'")

    @property
    def effective_z_grab_height(self) -> float:
        if self.z_grab_height is not None:
            return self.z_grab_height
        return self.board_surface_z_mm + self.neck_engage_height_mm

    @property
    def effective_cell_size_x_mm(self) -> float:
        return self.cell_size_mm if self.cell_size_x_mm is None else self.cell_size_x_mm

    @property
    def effective_cell_size_y_mm(self) -> float:
        return self.cell_size_mm if self.cell_size_y_mm is None else self.cell_size_y_mm


def derive_settings_from_a1(
    settings: Settings,
    a1_x_mm: float,
    a1_y_mm: float,
    a1_z_mm: float,
) -> Settings:
    """Derive all board, graveyard, Z-travel, retreat, and park coordinates from A1.

    The caller holds the rook on a1 by the neck at (a1_x_mm, a1_y_mm, a1_z_mm)
    in board/tool coordinates. No coordinates are persisted to disk.
    """
    from dataclasses import replace

    cell_x = settings.effective_cell_size_x_mm
    cell_y = settings.effective_cell_size_y_mm
    half_cell_y = round(cell_y / 2.0, 2)

    board_origin_x_mm = round(a1_x_mm - cell_x / 2.0, 6)
    board_origin_y_mm = round(a1_y_mm - cell_y / 2.0, 6)
    z_grab_height = round(a1_z_mm, 2)
    z_travel_safe = round(a1_z_mm + settings.z_lift_after_pick_mm, 2)

    # Center horizontally over the board (midpoint between files d and e).
    park_x_mm = round(a1_x_mm + 3.5 * cell_x, 2)
    # Bed at its maximum safe Y (300 mm when tool_offset_y is 0).
    max_y_board = round(settings.motion_y_max_mm + settings.tool_offset_y, 2)

    graveyard_first_x_mm = round(a1_x_mm + settings.graveyard_offset_x_from_a1_mm, 2)
    graveyard_row1_y_mm = round(a1_y_mm + settings.graveyard_row1_offset_y_mm, 2)
    graveyard_row2_y_mm = round(a1_y_mm + settings.graveyard_row2_offset_y_mm, 2)
    graveyard_row3_y_mm = round(a1_y_mm + settings.graveyard_row3_offset_y_mm, 2)
    graveyard_gap_y_mm = round(
        graveyard_row1_y_mm
        - (board_origin_y_mm + 8.0 * cell_y + settings.board_border_y_mm),
        6,
    )
    graveyard_z_mm = round(a1_z_mm + settings.graveyard_z_offset_from_a1_mm, 2)

    min_a1_y = settings.motion_y_min_mm + settings.tool_offset_y + half_cell_y
    if a1_y_mm < min_a1_y:
        raise ValueError(
            f"A1 Y={a1_y_mm:.2f} mm is too close to motion_y_min_mm={settings.motion_y_min_mm:.1f} "
            f"for a half-square retreat ({half_cell_y:.2f} mm); need Y >= {min_a1_y:.2f} mm"
        )
    if graveyard_z_mm < 0.0:
        raise ValueError(
            f"Derived graveyard Z={graveyard_z_mm:.2f} mm is negative "
            f"(a1_z={a1_z_mm:.2f} + offset={settings.graveyard_z_offset_from_a1_mm:.2f})"
        )
    if graveyard_row3_y_mm > settings.motion_y_max_mm:
        raise ValueError(
            f"Derived graveyard row 3 Y={graveyard_row3_y_mm:.2f} mm exceeds "
            f"motion_y_max_mm={settings.motion_y_max_mm:.1f} mm "
            f"(a1_y={a1_y_mm:.2f} + offset={settings.graveyard_row3_offset_y_mm:.2f})"
        )

    return replace(
        settings,
        board_origin_x_mm=board_origin_x_mm,
        board_origin_y_mm=board_origin_y_mm,
        graveyard_first_x_mm=graveyard_first_x_mm,
        graveyard_row1_y_mm=graveyard_row1_y_mm,
        graveyard_row2_y_mm=graveyard_row2_y_mm,
        graveyard_row3_y_mm=graveyard_row3_y_mm,
        graveyard_gap_y_mm=graveyard_gap_y_mm,
        graveyard_z_mm=graveyard_z_mm,
        z_grab_height=z_grab_height,
        z_travel_safe=z_travel_safe,
        vision_park_z_mm=z_travel_safe,
        park_x_mm=park_x_mm,
        park_y_mm=max_y_board,
        vision_park_y_mm=max_y_board,
        fork_approach_mm=half_cell_y,
        fork_release_retreat_y_mm=half_cell_y,
    )