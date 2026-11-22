"""Conservative occupancy-aware XY routing over square centers.

No path = no motor command. Physical calibration, clearance and capture-bay
geometry must be verified on the real mechanism before motor enabling.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass


class PathUnavailable(ValueError):
    pass


def grid(square: str) -> tuple[int, int]:
    if len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid square {square}")
    return ord(square[0]) - ord("a"), int(square[1]) - 1


def route(source: tuple[int, int], target: tuple[int, int], blocked: set[tuple[int, int]],
          allow_offboard: bool = False) -> list[tuple[int, int]]:
    low, high = (-1, 8) if allow_offboard else (0, 7)
    if source == target:
        return [source]
    queue = deque([source]); back = {source: None}
    # Axis-aligned only; diagonals can clip pieces in neighboring squares.
    while queue:
        x, y = queue.popleft()
        for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if min(nxt) < low or max(nxt) > high or nxt in blocked or nxt in back:
                continue
            back[nxt] = (x, y)
            if nxt == target:
                result = [target]; step = target
                while back[step] is not None:
                    step = back[step]; result.append(step)
                return result[::-1]
            queue.append(nxt)
    raise PathUnavailable(f"No collision-free square-center path from {source} to {target}")


def plan_actions(actions: dict, occupied: set[str], *, allow_offboard: bool = False,
                 next_capture_slot: int = 0) -> list[dict]:
    """Produce hardware transfer commands, including capture storage if calibrated.

    Capture slots are outside the right edge at x=8, y=0..7. Only eight slots
    are offered; any more require a redesigned holder and calibration.
    """
    blocked = {grid(square) for square in occupied}
    commands = []; slot = next_capture_slot
    for removal in actions.get("removals", []):
        if not allow_offboard:
            raise PathUnavailable("Captures require an explicitly calibrated offboard capture bay")
        if slot >= 8:
            raise PathUnavailable("Capture storage full")
        frm = grid(removal["at"]); to = (8, slot)
        if frm not in blocked:
            raise PathUnavailable(f"Expected a captured piece at {removal['at']}")
        blocked.remove(frm)
        via = route(frm, to, blocked, allow_offboard=True)
        commands.append({"type": "transfer", "waypoints": [{"x": x, "y": y} for x, y in via]})
        blocked.add(to); slot += 1
    for move in actions.get("moves", []):
        frm, to = grid(move["from"]), grid(move["to"])
        if frm not in blocked or to in blocked:
            raise PathUnavailable(f"Physical occupancy conflict {move['from']} -> {move['to']}")
        blocked.remove(frm)
        via = route(frm, to, blocked, allow_offboard=allow_offboard)
        commands.append({"type": "transfer", "waypoints": [{"x": x, "y": y} for x, y in via]})
        blocked.add(to)
    return commands
