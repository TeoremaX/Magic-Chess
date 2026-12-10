"""Overhead pick-and-place XY routing and 290x290 mm board mapping (25 mm squares).

Supports direct overhead transfer (lifting pieces above Z_TRAVEL_SAFE) as well as
legacy square-center BFS routing for software-only compatibility tests.
"""
from __future__ import annotations
from collections import deque


class PathUnavailable(ValueError):
    pass


def grid(square: str) -> tuple[int, int]:
    """Convierte 'a1'..'h8' a coordenadas lógicas (0..7, 0..7)."""
    if len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid square {square}")
    return ord(square[0]) - ord("a"), int(square[1]) - 1

def capture_slot_coord(slot_index: int) -> tuple[int, int]:
    """Devuelve hasta 16 huecos de cementerio: 0..7 derecha (gx=8), 8..15 izquierda (gx=-1)."""
    if 0 <= slot_index < 8:
        return (8, slot_index)
    if 8 <= slot_index < 16:
        return (-1, slot_index - 8)
    raise PathUnavailable("Capture storage full (16/16 slots used)")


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

def logical_to_bed_mm(gx: int, gy: int, cell_size_mm: float = 25.0,
                      origin_x_mm: float = 45.0, origin_y_mm: float = 70.0,
                      board_color: str = "white") -> tuple[float, float]:
    """Traduce (gx in -1..8, gy in 0..7) al plano 290x290 mm rotando 180° si board_color == 'black'."""
    if not (0 <= gy <= 7):
        raise PathUnavailable(f"Grid Y {gy} outside playable rows 0..7")

    # Rotar 180° solo las casillas jugables (0..7); los cementerios (-1 y 8) quedan en los bordes físicos
    phys_gx = (7 - gx) if (board_color == "black" and 0 <= gx <= 7) else gx
    phys_gy = (7 - gy) if (board_color == "black") else gy

    if phys_gx == -1:
        x_mm = origin_x_mm / 2.0
    elif 0 <= phys_gx <= 7:
        x_mm = origin_x_mm + (phys_gx + 0.5) * cell_size_mm
    elif phys_gx == 8:
        x_mm = origin_x_mm + (8.0 * cell_size_mm) + 22.5
    else:
        raise PathUnavailable(f"Grid X {gx} outside board and cemeteries (-1..8)")

    y_mm = origin_y_mm + (phys_gy + 0.5) * cell_size_mm
    if not (0.0 <= x_mm <= 300.0 and 0.0 <= y_mm <= 300.0):
        raise PathUnavailable(f"Coordinate ({x_mm:.1f}, {y_mm:.1f}) mm outside 300x300 mm bed")
    return round(x_mm, 2), round(y_mm, 2)


def _build_transfer(via: list[tuple[int, int]], cell_size_mm: float,
                    origin_x_mm: float, origin_y_mm: float,
                    action: str = "move", overhead: bool = False,
                    board_color: str = "white") -> dict:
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
        )
        waypoints.append({"x": gx, "y": gy, "x_mm": x_mm, "y_mm": y_mm})
    return {
        "type": "transfer",
        "action": action,
        "waypoints": waypoints,
    }


def plan_actions(actions: dict, occupied: set[str], *, allow_offboard: bool = False,
                 next_capture_slot: int = 0, overhead: bool = False,
                 cell_size_mm: float = 25.0, origin_x_mm: float = 45.0,
                 origin_y_mm: float = 70.0, board_color: str = "white") -> list[dict]:
    """Genera los comandos físicos de pick & place para la Sidewinder X2."""
    blocked = {grid(square) for square in occupied}
    commands: list[dict] = []
    slot = next_capture_slot

    for removal in actions.get("removals", []):
        if not allow_offboard:
            raise PathUnavailable("Captures require an explicitly calibrated offboard capture bay")
        frm = grid(removal["at"])
        to = capture_slot_coord(slot)
        if frm not in blocked:
            raise PathUnavailable(f"Expected a captured piece at {removal['at']}")
        blocked.remove(frm)
        via = [frm, to] if overhead else route(frm, to, blocked, allow_offboard=True)
        commands.append(_build_transfer(via, cell_size_mm, origin_x_mm, origin_y_mm,
                                        action="capture", overhead=overhead, board_color=board_color))
        blocked.add(to)
        slot += 1

    for move in actions.get("moves", []):
        frm, to = grid(move["from"]), grid(move["to"])
        if frm not in blocked or to in blocked:
            raise PathUnavailable(f"Physical occupancy conflict {move['from']} -> {move['to']}")
        blocked.remove(frm)
        via = [frm, to] if overhead else route(frm, to, blocked, allow_offboard=allow_offboard)
        commands.append(_build_transfer(via, cell_size_mm, origin_x_mm, origin_y_mm,
                                        action="move", overhead=overhead, board_color=board_color))
        blocked.add(to)

    return commands