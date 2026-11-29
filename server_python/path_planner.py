"""Overhead pick-and-place XY routing and 10x10 (300x300 mm) bed mapping.

Supports direct overhead transfer (lifting pieces above Z_TRAVEL_SAFE) as well as
legacy square-center BFS routing for software-only compatibility tests.
"""
from __future__ import annotations
from collections import deque

# Reservas en fila y=8 (columnas físicas 1..8 -> lógicas 0..7)
RESERVE_SLOTS: dict[tuple[str, str], tuple[int, int]] = {
    ("white", "queen"): (0, 8),
    ("white", "rook"): (1, 8),
    ("white", "bishop"): (2, 8),
    ("white", "knight"): (3, 8),
    ("black", "queen"): (4, 8),
    ("black", "rook"): (5, 8),
    ("black", "bishop"): (6, 8),
    ("black", "knight"): (7, 8),
}

PARK_GRID: tuple[int, int] = (8, 9)  # Esquina física (9, 9) -> (285, 285) mm


class PathUnavailable(ValueError):
    pass


def grid(square: str) -> tuple[int, int]:
    """Convierte 'a1'..'h8' a coordenadas lógicas (0..7, 0..7)."""
    if len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid square {square}")
    return ord(square[0]) - ord("a"), int(square[1]) - 1


def logical_to_bed_mm(gx: int, gy: int, cell_size_mm: float = 30.0) -> tuple[float, float]:
    """Traduce coordenadas lógicas (gx in -1..8, gy in 0..9) al centro en mm de la cama 10x10.

    - gx = -1 -> columna física 0 (cementerio izquierdo, 15 mm)
    - gx = 0..7 -> columnas físicas 1..8 (tablero a..h, 45..255 mm)
    - gx = 8 -> columna física 9 (cementerio derecho, 285 mm)
    - gy = 0..7 -> filas físicas 0..7 (filas 1..8, 15..225 mm)
    - gy = 8 -> fila física 8 (reservas de coronación, 255 mm)
    - gy = 9 -> fila física 9 (zona de aparcamiento/margen, 285 mm)
    """
    bed_col = gx + 1
    bed_row = gy
    if not (0 <= bed_col <= 9 and 0 <= bed_row <= 9):
        raise PathUnavailable(f"Grid coordinate ({gx}, {gy}) outside 300x300 mm bed")
    x_mm = (bed_col + 0.5) * cell_size_mm
    y_mm = (bed_row + 0.5) * cell_size_mm
    return round(x_mm, 2), round(y_mm, 2)


def capture_slot_coord(slot_index: int) -> tuple[int, int]:
    """Devuelve hasta 16 huecos de cementerio: 0..7 derecha (gx=8), 8..15 izquierda (gx=-1)."""
    if 0 <= slot_index < 8:
        return (8, slot_index)
    if 8 <= slot_index < 16:
        return (-1, slot_index - 8)
    raise PathUnavailable("Capture storage full (16/16 slots used)")


def route(source: tuple[int, int], target: tuple[int, int], blocked: set[tuple[int, int]],
          allow_offboard: bool = False) -> list[tuple[int, int]]:
    """Ruta en 2D (solo necesaria si no se eleva la pieza por encima del Rey)."""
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


def _build_transfer(via: list[tuple[int, int]], cell_size_mm: float,
                    action: str = "move", overhead: bool = False) -> dict:
    if not overhead:
        return {
            "type": "transfer",
            "waypoints": [{"x": gx, "y": gy} for gx, gy in via],
        }
    waypoints = []
    for gx, gy in via:
        x_mm, y_mm = logical_to_bed_mm(gx, gy, cell_size_mm)
        waypoints.append({"x": gx, "y": gy, "x_mm": x_mm, "y_mm": y_mm})
    return {
        "type": "transfer",
        "action": action,
        "waypoints": waypoints,
    }


def plan_actions(actions: dict, occupied: set[str], *, allow_offboard: bool = False,
                 next_capture_slot: int = 0, overhead: bool = False,
                 cell_size_mm: float = 30.0) -> list[dict]:
    """Genera los comandos físicos de pick & place para la Sidewinder X2 (300x300 mm).

    Con overhead=True el cabezal viaja en línea recta a Z segura sin rodear piezas.
    """
    blocked = {grid(square) for square in occupied}
    commands: list[dict] = []
    slot = next_capture_slot

    # 1. Retirar piezas capturadas al cementerio lateral
    for removal in actions.get("removals", []):
        if not allow_offboard:
            raise PathUnavailable("Captures require an explicitly calibrated offboard capture bay")
        frm = grid(removal["at"])
        to = capture_slot_coord(slot)
        if frm not in blocked:
            raise PathUnavailable(f"Expected a captured piece at {removal['at']}")
        blocked.remove(frm)
        via = [frm, to] if overhead else route(frm, to, blocked, allow_offboard=True)
        commands.append(_build_transfer(via, cell_size_mm, action="capture", overhead=overhead))
        blocked.add(to)
        slot += 1

    # 2. Mover pieza(s) principal(es) (incluye los 2 pasos del enroque)
    for move in actions.get("moves", []):
        frm, to = grid(move["from"]), grid(move["to"])
        if frm not in blocked or to in blocked:
            raise PathUnavailable(f"Physical occupancy conflict {move['from']} -> {move['to']}")
        blocked.remove(frm)
        via = [frm, to] if overhead else route(frm, to, blocked, allow_offboard=allow_offboard)
        commands.append(_build_transfer(via, cell_size_mm, action="move", overhead=overhead))
        blocked.add(to)

    return commands