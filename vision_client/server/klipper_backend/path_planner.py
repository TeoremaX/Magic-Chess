"""Overhead pick-and-place routing with configurable physical coordinates.

Supports direct overhead transfer (lifting pieces above Z_TRAVEL_SAFE) as well as
legacy square-center BFS routing for software-only compatibility tests.
"""
from __future__ import annotations
from collections import deque

BED_X_MIN_MM = 0.0
BED_X_MAX_MM = 218.0
BED_Y_MIN_MM = 0.0
BED_Y_MAX_MM = 300.0
GRAVEYARD_COLUMNS = 12
GRAVEYARD_ROWS = 3
GRAVEYARD_ROW3_COLUMNS = (1, 2, 3, 4, 5, 8, 9)
GRAVEYARD_ROW_Y_MM = (241.0, 272.0, 297.0)
GRAVEYARD_TOTAL_SLOTS = GRAVEYARD_COLUMNS * (GRAVEYARD_ROWS - 1) + len(GRAVEYARD_ROW3_COLUMNS)
LEGACY_GRAVEYARD_SLOT_COUNT = 36
LEGACY_MANUAL_RESERVE_SLOT_IDS = frozenset(
    range(GRAVEYARD_TOTAL_SLOTS, LEGACY_GRAVEYARD_SLOT_COUNT)
)
GRAVEYARD_FIRST_X_MM = 7.7
GRAVEYARD_STEP_X_MM = 18.0
DEFAULT_CELL_SIZE_MM = 27.43
DEFAULT_CELL_SIZE_X_MM = 192.0 / 7.0
DEFAULT_CELL_SIZE_Y_MM = 188.0 / 7.0
INITIAL_RESERVE_PIECE_TYPES = {
    28: "queen",
    29: "queen",
    30: "rook",
}
INITIAL_RESERVE_COLORS = {
    28: "white",
    29: "white",
    30: "white",
}
# Three physical promotion reserves occupy slots 28-30, leaving 28 capture places.
INITIAL_RESERVE_COUNT = len(INITIAL_RESERVE_PIECE_TYPES)
GRAVEYARD_CAPTURE_CAPACITY = GRAVEYARD_TOTAL_SLOTS - INITIAL_RESERVE_COUNT


class PathUnavailable(ValueError):
    pass


def grid(square: str) -> tuple[int, int]:
    """Convierte 'a1'..'h8' a coordenadas lógicas (0..7, 0..7)."""
    if len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid square {square}")
    return ord(square[0]) - ord("a"), int(square[1]) - 1

def capture_slot_coord(slot_index: int) -> tuple[int, int]:
    """Return a legacy off-board grid location for non-overhead routes."""
    if 0 <= slot_index < 8:
        return (8, slot_index)
    if 8 <= slot_index < 16:
        return (-1, slot_index - 8)
    raise PathUnavailable("Capture storage full (16/16 slots used)")


def graveyard_slot_xy(slot_index: int, cell_size_mm: float | None = None,
                      origin_y_mm: float = 1.571429,
                      first_x_mm: float = GRAVEYARD_FIRST_X_MM,
                      step_x_mm: float = GRAVEYARD_STEP_X_MM,
                      columns: int = GRAVEYARD_COLUMNS,
                      rows: int = GRAVEYARD_ROWS,
                      board_border_y_mm: float = 0.0,
                      gap_y_mm: float = 24.571429,
                      step_y_mm: float = 25.0,
                      piece_radius_mm: float = 7.7,
                      side: str = "back",
                      x_min_mm: float = BED_X_MIN_MM,
                      x_max_mm: float = BED_X_MAX_MM,
                      y_min_mm: float = BED_Y_MIN_MM,
                      y_max_mm: float = BED_Y_MAX_MM,
                      cell_size_y_mm: float | None = None,
                      row_y_mm: tuple[float, ...] | None = GRAVEYARD_ROW_Y_MM) -> tuple[float, float]:
    """Map a slot into the configured cemetery rows beside the board."""
    cell_x = DEFAULT_CELL_SIZE_X_MM if cell_size_mm is None else cell_size_mm
    cell_y = (
        DEFAULT_CELL_SIZE_Y_MM if cell_size_mm is None else cell_size_mm
    ) if cell_size_y_mm is None else cell_size_y_mm
    sparse_last_row = columns == GRAVEYARD_COLUMNS and rows == GRAVEYARD_ROWS
    slot_count = GRAVEYARD_TOTAL_SLOTS if sparse_last_row else columns * rows
    if not (0 <= slot_index < slot_count):
        raise PathUnavailable(f"Graveyard slot {slot_index} outside 0..{slot_count - 1}")
    if not (cell_x > 0 and cell_y > 0 and step_x_mm >= 2 * piece_radius_mm
            and step_y_mm >= 2 * piece_radius_mm and columns > 0 and rows > 0
            and board_border_y_mm >= 0 and gap_y_mm >= piece_radius_mm
            and piece_radius_mm >= 0 and side in {"front", "back"}):
        raise PathUnavailable("Invalid graveyard geometry")
    if sparse_last_row and slot_index >= columns * (rows - 1):
        row = rows - 1
        col = GRAVEYARD_ROW3_COLUMNS[slot_index - columns * (rows - 1)]
    else:
        row, col = divmod(slot_index, columns)
    x_mm = first_x_mm + col * step_x_mm
    calibrated_rows = row_y_mm is not None and sparse_last_row
    if calibrated_rows and len(row_y_mm) != rows:
        raise PathUnavailable("Configured graveyard row centers do not match its row count")
    if calibrated_rows and side == "back":
        y_mm = row_y_mm[row]
    elif side == "back":
        y_mm = origin_y_mm + 8 * cell_y + board_border_y_mm + gap_y_mm + row * step_y_mm
    else:
        y_mm = origin_y_mm - board_border_y_mm - gap_y_mm - row * step_y_mm
    row3_center_approved = calibrated_rows and row == rows - 1 and side == "back"
    y_in_safe_range = (
        y_min_mm <= y_mm <= y_max_mm
        if row3_center_approved
        else y_min_mm + piece_radius_mm <= y_mm <= y_max_mm - piece_radius_mm
    )
    if not (x_min_mm + piece_radius_mm <= x_mm <= x_max_mm - piece_radius_mm
            and y_in_safe_range):
        raise PathUnavailable(f"Graveyard slot {slot_index} at ({x_mm:.1f}, {y_mm:.1f}) mm outside safe XY limits")
    return round(x_mm, 2), round(y_mm, 2)


def route(source: tuple[int, int], target: tuple[int, int], blocked: set[tuple[int, int]],
          allow_offboard: bool = False) -> list[tuple[int, int]]:
    """Ruta en 2D para tests unitarios sin elevación en Z."""
    low, high = (-1, 8) if allow_offboard else (0, 7)
    if source == target:
        return [source]
    queue = deque([source])
    back = {source: None}
    while queue:
        x, y = queue.popleft()
        for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if min(nxt) < low or max(nxt) > high or nxt in blocked or nxt in back:
                continue
            back[nxt] = (x, y)
            if nxt == target:
                result = [target]
                step = target
                while back[step] is not None:
                    step = back[step]
                    result.append(step)
                return result[::-1]
            queue.append(nxt)
    raise PathUnavailable(f"No collision-free square-center path from {source} to {target}")

def logical_to_bed_mm(gx: int, gy: int, cell_size_mm: float | None = None,
                      origin_x_mm: float = -6.014286, origin_y_mm: float = 1.571429,
                      board_color: str = "white",
                      x_min_mm: float = BED_X_MIN_MM,
                      x_max_mm: float = BED_X_MAX_MM,
                      y_min_mm: float = BED_Y_MIN_MM,
                      y_max_mm: float = BED_Y_MAX_MM,
                      cell_size_x_mm: float | None = None,
                      cell_size_y_mm: float | None = None) -> tuple[float, float]:
    """Map square centers from the outer corner of a1, rotating 180° for black."""
    if not (0 <= gy <= 7):
        raise PathUnavailable(f"Grid Y {gy} outside playable rows 0..7")
    shared_cell_size = DEFAULT_CELL_SIZE_MM if cell_size_mm is None else cell_size_mm
    default_cell_x = DEFAULT_CELL_SIZE_X_MM if cell_size_mm is None else shared_cell_size
    default_cell_y = DEFAULT_CELL_SIZE_Y_MM if cell_size_mm is None else shared_cell_size
    cell_x = default_cell_x if cell_size_x_mm is None else cell_size_x_mm
    cell_y = default_cell_y if cell_size_y_mm is None else cell_size_y_mm
    if cell_x <= 0 or cell_y <= 0:
        raise PathUnavailable("Cell dimensions must be positive")

    # Rotar 180° solo las casillas jugables (0..7); los cementerios (-1 y 8) quedan en los bordes físicos
    phys_gx = (7 - gx) if (board_color == "black" and 0 <= gx <= 7) else gx
    phys_gy = (7 - gy) if (board_color == "black") else gy

    if phys_gx == -1:
        x_mm = origin_x_mm / 2.0
    elif 0 <= phys_gx <= 7:
        x_mm = origin_x_mm + (phys_gx + 0.5) * cell_x
    elif phys_gx == 8:
        x_mm = origin_x_mm + (8.0 * cell_x) + 22.5
    else:
        raise PathUnavailable(f"Grid X {gx} outside board and cemeteries (-1..8)")

    y_mm = origin_y_mm + (phys_gy + 0.5) * cell_y
    if not (x_min_mm <= x_mm <= x_max_mm and y_min_mm <= y_mm <= y_max_mm):
        raise PathUnavailable(f"Coordinate ({x_mm:.1f}, {y_mm:.1f}) mm outside safe XY limits")
    return round(x_mm, 2), round(y_mm, 2)


def logical_to_bed_z_mm(gy: int, board_color: str,
                        row1_z_mm: float, rank8_delta_z_mm: float) -> float:
    if not 0 <= gy <= 7:
        raise PathUnavailable(f"Grid Y {gy} outside playable rows 0..7")
    physical_gy = 7 - gy if board_color == "black" else gy
    return round(row1_z_mm + physical_gy * rank8_delta_z_mm / 7.0, 2)


def _build_metric_transfer(waypoints: list[dict], action: str) -> dict:
    return {"type": "transfer", "action": action, "waypoints": waypoints}


def _build_transfer(via: list[tuple[int, int]], cell_size_mm: float,
                    origin_x_mm: float, origin_y_mm: float,
                    action: str = "move", overhead: bool = False,
                    board_color: str = "white",
                    x_min_mm: float = BED_X_MIN_MM,
                    x_max_mm: float = BED_X_MAX_MM,
                    y_min_mm: float = BED_Y_MIN_MM,
                    y_max_mm: float = BED_Y_MAX_MM,
                    cell_size_x_mm: float | None = None,
                    cell_size_y_mm: float | None = None,
                    board_z_row1_mm: float | None = None,
                    board_z_delta_rank8_mm: float = 0.0) -> dict:
    if not overhead:
        return {
            "type": "transfer",
            "waypoints": [{"x": gx, "y": gy} for gx, gy in via],
        }
    waypoints = []
    for gx, gy in via:
        x_mm, y_mm = logical_to_bed_mm(
            gx, gy,
            cell_size_mm=cell_size_mm,
            origin_x_mm=origin_x_mm,
            origin_y_mm=origin_y_mm,
            board_color=board_color,
            x_min_mm=x_min_mm,
            x_max_mm=x_max_mm,
            y_min_mm=y_min_mm,
            y_max_mm=y_max_mm,
            cell_size_x_mm=cell_size_x_mm,
            cell_size_y_mm=cell_size_y_mm,
        )
        waypoint = {"x": gx, "y": gy, "x_mm": x_mm, "y_mm": y_mm}
        if board_z_row1_mm is not None:
            waypoint["z_mm"] = logical_to_bed_z_mm(
                gy, board_color, board_z_row1_mm, board_z_delta_rank8_mm
            )
        waypoints.append(waypoint)
    return {
        "type": "transfer",
        "action": action,
        "waypoints": waypoints,
    }


def plan_actions(actions: dict, occupied: set[str], *, allow_offboard: bool = False,
                 available_graveyard_slots: list[int] | None = None, overhead: bool = False,
                 cell_size_mm: float | None = None, origin_x_mm: float = -6.014286,
                 origin_y_mm: float = 1.571429, board_color: str = "white",
                 graveyard_first_x_mm: float = GRAVEYARD_FIRST_X_MM,
                 graveyard_step_x_mm: float = GRAVEYARD_STEP_X_MM,
                 graveyard_columns: int = GRAVEYARD_COLUMNS,
                 graveyard_rows: int = GRAVEYARD_ROWS,
                 graveyard_side: str = "back",
                 board_border_y_mm: float = 0.0,
                 graveyard_gap_y_mm: float = 24.571429,
                 graveyard_step_y_mm: float = 25.0,
                 graveyard_piece_radius_mm: float = 7.7,
                 fork_approach_mm: float = 27.5,
                 fork_release_retreat_y_mm: float = 12.0,
                 x_min_mm: float = BED_X_MIN_MM,
                 x_max_mm: float = BED_X_MAX_MM,
                 y_min_mm: float = BED_Y_MIN_MM,
                 y_max_mm: float = BED_Y_MAX_MM,
                 promotion_piece: str | None = None,
                 promotion_reserve_slot: int | None = None,
                 cell_size_x_mm: float | None = None,
                 cell_size_y_mm: float | None = None,
                 board_z_row1_mm: float | None = None,
                 board_z_delta_rank8_mm: float = 0.0,
                 graveyard_z_mm: float | None = None,
                 graveyard_row_y_mm: tuple[float, ...] | None = GRAVEYARD_ROW_Y_MM) -> list[dict]:
    """Genera los comandos físicos de pick & place para la Sidewinder X2."""
    shared_cell_size = DEFAULT_CELL_SIZE_MM if cell_size_mm is None else cell_size_mm
    default_cell_x = DEFAULT_CELL_SIZE_X_MM if cell_size_mm is None else shared_cell_size
    default_cell_y = DEFAULT_CELL_SIZE_Y_MM if cell_size_mm is None else shared_cell_size
    cell_x = default_cell_x if cell_size_x_mm is None else cell_size_x_mm
    cell_y = default_cell_y if cell_size_y_mm is None else cell_size_y_mm
    if cell_x <= 0 or cell_y <= 0:
        raise PathUnavailable("Cell dimensions must be positive")
    blocked = {grid(square) for square in occupied}
    commands: list[dict] = []
    available_slots = (
        list(range(GRAVEYARD_CAPTURE_CAPACITY))
        if available_graveyard_slots is None
        else list(available_graveyard_slots)
    )
    if (len(available_slots) != len(set(available_slots))
            or any(type(slot) is not int or not 0 <= slot < GRAVEYARD_TOTAL_SLOTS
                   for slot in available_slots)):
        raise PathUnavailable("Invalid available graveyard slots")
    available_slots.sort()
    legacy_capture_slot = 0

    def board_waypoint(gx: int, gy: int) -> dict:
        x_mm, y_mm = logical_to_bed_mm(
            gx, gy, shared_cell_size, origin_x_mm, origin_y_mm, board_color,
            x_min_mm, x_max_mm, y_min_mm, y_max_mm,
            cell_size_x_mm=cell_x, cell_size_y_mm=cell_y,
        )
        waypoint = {"x": gx, "y": gy, "x_mm": x_mm, "y_mm": y_mm}
        if board_z_row1_mm is not None:
            waypoint["z_mm"] = logical_to_bed_z_mm(
                gy, board_color, board_z_row1_mm, board_z_delta_rank8_mm
            )
        return waypoint

    def graveyard_waypoint(slot: int, **extra) -> dict:
        x_mm, y_mm = graveyard_slot_xy(
            slot, shared_cell_size, origin_y_mm, graveyard_first_x_mm,
            graveyard_step_x_mm, graveyard_columns, graveyard_rows,
            board_border_y_mm, graveyard_gap_y_mm, graveyard_step_y_mm,
            graveyard_piece_radius_mm, graveyard_side,
            x_min_mm, x_max_mm, y_min_mm, y_max_mm,
            cell_size_y_mm=cell_y,
            row_y_mm=graveyard_row_y_mm,
        )
        waypoint = {"slot": slot, "x_mm": x_mm, "y_mm": y_mm, **extra}
        if graveyard_z_mm is not None:
            waypoint["z_mm"] = graveyard_z_mm
        return waypoint

    for removal in actions.get("removals", []):
        if not allow_offboard:
            raise PathUnavailable("Captures require an explicitly calibrated offboard capture bay")
        frm = grid(removal["at"])
        if frm not in blocked:
            raise PathUnavailable(f"Expected a captured piece at {removal['at']}")
        blocked.remove(frm)
        if overhead:
            if not available_slots:
                raise PathUnavailable("Capture graveyard full; no empty physical slot remains")
            slot = available_slots.pop(0)
            graveyard_board_direction = -1 if graveyard_side == "back" else 1
            destination = graveyard_waypoint(
                slot,
                retreat_mm=fork_release_retreat_y_mm,
                retreat_direction_y=graveyard_board_direction,
            )
            commands.append(_build_metric_transfer([
                board_waypoint(*frm),
                destination,
            ], "capture"))
        else:
            to = capture_slot_coord(legacy_capture_slot)
            via = route(frm, to, blocked, allow_offboard=True)
            commands.append(_build_transfer(via, shared_cell_size, origin_x_mm, origin_y_mm,
                                            action="capture", overhead=False, board_color=board_color,
                                            x_min_mm=x_min_mm, x_max_mm=x_max_mm,
                                            y_min_mm=y_min_mm, y_max_mm=y_max_mm))
            blocked.add(to)
            legacy_capture_slot += 1
    for move in actions.get("moves", []):
        frm, to = grid(move["from"]), grid(move["to"])
        if frm not in blocked or to in blocked:
            raise PathUnavailable(f"Physical occupancy conflict {move['from']} -> {move['to']}")
        blocked.remove(frm)
        if promotion_reserve_slot is not None:
            if not overhead or promotion_piece is None:
                raise PathUnavailable("Automatic promotion requires an overhead promotion piece")
            if not 0 <= promotion_reserve_slot < GRAVEYARD_TOTAL_SLOTS:
                raise PathUnavailable("Promotion piece slot outside the graveyard")
            if promotion_reserve_slot in available_slots:
                raise PathUnavailable("Promotion piece slot is marked empty")
            if promotion_piece not in {"queen", "rook", "bishop", "knight"}:
                raise PathUnavailable("Invalid promotion piece type")
            graveyard_board_direction = -1 if graveyard_side == "back" else 1
            reserve_start = graveyard_waypoint(
                promotion_reserve_slot,
                approach_mm=fork_approach_mm,
                approach_direction_y=graveyard_board_direction,
            )
            reserve_end = graveyard_waypoint(
                promotion_reserve_slot,
                retreat_mm=fork_release_retreat_y_mm,
                retreat_direction_y=graveyard_board_direction,
            )
            commands.append(_build_metric_transfer([
                {"graveyard_slot": promotion_reserve_slot, **{
                    key: value for key, value in reserve_start.items() if key != "slot"
                }},
                {**board_waypoint(*to), "retreat_mm": fork_release_retreat_y_mm},
            ], "promotion_reserve"))
            commands.append(_build_metric_transfer([
                board_waypoint(*frm),
                reserve_end,
            ], "promotion_pawn"))
            blocked.add(to)
            continue
        via = [frm, to] if overhead else route(frm, to, blocked, allow_offboard=allow_offboard)
        commands.append(_build_transfer(via, shared_cell_size, origin_x_mm, origin_y_mm,
                                        action="move", overhead=overhead, board_color=board_color,
                                        x_min_mm=x_min_mm, x_max_mm=x_max_mm,
                                        y_min_mm=y_min_mm, y_max_mm=y_max_mm,
                                        cell_size_x_mm=cell_x, cell_size_y_mm=cell_y,
                                        board_z_row1_mm=board_z_row1_mm,
                                        board_z_delta_rank8_mm=board_z_delta_rank8_mm))
        blocked.add(to)

    return commands
