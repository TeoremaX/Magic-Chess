"""Staged, environment-configured test utility for the static fork.

Configured coordinates are staged but remain physically unverified. Sends
require --step, initialized XYZ, and interactive confirmation.
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server_python.config import Settings, derive_settings_from_a1
from server_python.path_planner import (
    GRAVEYARD_CAPTURE_CAPACITY,
    GRAVEYARD_ROW3_COLUMNS,
    GRAVEYARD_TOTAL_SLOTS,
)

SETTINGS = Settings()

MOONRAKER_URL = SETTINGS.moonraker_url
CELL_SIZE_MM = SETTINGS.cell_size_mm
CELL_X_MM = SETTINGS.effective_cell_size_x_mm
CELL_Y_MM = SETTINGS.effective_cell_size_y_mm
A1_CENTER_X = round(SETTINGS.board_origin_x_mm + CELL_X_MM / 2, 2)
A1_CENTER_Y = round(SETTINGS.board_origin_y_mm + CELL_Y_MM / 2, 2)

Z_BOARD_SURFACE = SETTINGS.board_surface_z_mm
Z_GRAB = SETTINGS.effective_z_grab_height
Z_TRAVEL = SETTINGS.z_travel_safe

FORK_SLIDE_Y = SETTINGS.fork_release_retreat_y_mm
FORK_APPROACH_Y = SETTINGS.fork_approach_mm
XY_TRAVEL_FEED = SETTINGS.fork_xy_travel_feedrate
XY_APPROACH_FEED = SETTINGS.fork_xy_approach_feedrate
XY_RELEASE_FEED = SETTINGS.fork_xy_release_feedrate
Z_UP_PIECE_FEED = SETTINGS.fork_z_up_piece_feedrate
Z_UP_EMPTY_FEED = SETTINGS.fork_z_up_empty_feedrate
Z_DOWN_FEED = SETTINGS.fork_z_down_feedrate

X_MIN, X_MAX = SETTINGS.motion_x_min_mm, SETTINGS.motion_x_max_mm
Y_MIN, Y_MAX = SETTINGS.motion_y_min_mm, SETTINGS.motion_y_max_mm
Z_MIN, Z_MAX_SAFE = SETTINGS.motion_z_min_mm, SETTINGS.motion_z_max_mm

# === CEMENTERIO (31 posiciones fisicas; cinco reservas quedan fuera) ===
GRAVEYARD_COLS = SETTINGS.graveyard_columns
GRAVEYARD_ROWS = SETTINGS.graveyard_rows
GRAVEYARD_SIDE = SETTINGS.graveyard_side
GRAVEYARD_FIRST_X = SETTINGS.graveyard_first_x_mm
GRAVEYARD_STEP_X = SETTINGS.graveyard_step_x_mm
GRAVEYARD_ROW1_Y = SETTINGS.graveyard_row1_y_mm
GRAVEYARD_ROW2_Y = SETTINGS.graveyard_row2_y_mm
GRAVEYARD_ROW3_Y = SETTINGS.graveyard_row3_y_mm
GRAVEYARD_STEP_Y = SETTINGS.graveyard_step_y_mm
PROMOTION_RESERVE_SLOTS = {
    "reswq1": 28, "reswq2": 29, "reswr": 30,
}


def configure(settings: Settings) -> None:
    global SETTINGS, MOONRAKER_URL, CELL_SIZE_MM, CELL_X_MM, CELL_Y_MM, A1_CENTER_X, A1_CENTER_Y
    global Z_BOARD_SURFACE, Z_GRAB, Z_TRAVEL, FORK_SLIDE_Y, FORK_APPROACH_Y
    global XY_TRAVEL_FEED, XY_APPROACH_FEED, XY_RELEASE_FEED
    global Z_UP_PIECE_FEED, Z_UP_EMPTY_FEED, Z_DOWN_FEED
    global X_MIN, X_MAX, Y_MIN, Y_MAX, Z_MIN, Z_MAX_SAFE
    global GRAVEYARD_COLS, GRAVEYARD_ROWS, GRAVEYARD_SIDE
    global GRAVEYARD_FIRST_X, GRAVEYARD_STEP_X
    global GRAVEYARD_ROW1_Y, GRAVEYARD_ROW2_Y, GRAVEYARD_ROW3_Y, GRAVEYARD_STEP_Y

    SETTINGS = settings
    MOONRAKER_URL = settings.moonraker_url
    CELL_SIZE_MM = settings.cell_size_mm
    CELL_X_MM = settings.effective_cell_size_x_mm
    CELL_Y_MM = settings.effective_cell_size_y_mm
    A1_CENTER_X = round(settings.board_origin_x_mm + CELL_X_MM / 2, 2)
    A1_CENTER_Y = round(settings.board_origin_y_mm + CELL_Y_MM / 2, 2)
    Z_BOARD_SURFACE = settings.board_surface_z_mm
    Z_GRAB = settings.effective_z_grab_height
    Z_TRAVEL = settings.z_travel_safe
    FORK_SLIDE_Y = settings.fork_release_retreat_y_mm
    FORK_APPROACH_Y = settings.fork_approach_mm
    XY_TRAVEL_FEED = settings.fork_xy_travel_feedrate
    XY_APPROACH_FEED = settings.fork_xy_approach_feedrate
    XY_RELEASE_FEED = settings.fork_xy_release_feedrate
    Z_UP_PIECE_FEED = settings.fork_z_up_piece_feedrate
    Z_UP_EMPTY_FEED = settings.fork_z_up_empty_feedrate
    Z_DOWN_FEED = settings.fork_z_down_feedrate
    X_MIN, X_MAX = settings.motion_x_min_mm, settings.motion_x_max_mm
    Y_MIN, Y_MAX = settings.motion_y_min_mm, settings.motion_y_max_mm
    Z_MIN, Z_MAX_SAFE = settings.motion_z_min_mm, settings.motion_z_max_mm
    GRAVEYARD_COLS, GRAVEYARD_ROWS = settings.graveyard_columns, settings.graveyard_rows
    GRAVEYARD_SIDE = settings.graveyard_side
    GRAVEYARD_FIRST_X = settings.graveyard_first_x_mm
    GRAVEYARD_STEP_X = settings.graveyard_step_x_mm
    GRAVEYARD_ROW1_Y = settings.graveyard_row1_y_mm
    GRAVEYARD_ROW2_Y = settings.graveyard_row2_y_mm
    GRAVEYARD_ROW3_Y = settings.graveyard_row3_y_mm
    GRAVEYARD_STEP_Y = settings.graveyard_step_y_mm


def graveyard_slot_xy(slot: int) -> tuple[float, float]:
    max_slots = GRAVEYARD_TOTAL_SLOTS
    if not (0 <= slot < max_slots):
        raise ValueError(f"Hueco invalido: {slot} (rango 0..{max_slots - 1}; retirar a mano si se llena)")
    radius = SETTINGS.graveyard_piece_radius_mm
    if (SETTINGS.graveyard_gap_y_mm < radius
            or GRAVEYARD_STEP_X < 2 * radius or GRAVEYARD_STEP_Y < 2 * radius):
        raise ValueError("La geometria del cementerio solapa la base de las piezas")
    if slot >= GRAVEYARD_COLS * (GRAVEYARD_ROWS - 1):
        row = GRAVEYARD_ROWS - 1
        col = GRAVEYARD_ROW3_COLUMNS[slot - GRAVEYARD_COLS * (GRAVEYARD_ROWS - 1)]
    else:
        row, col = divmod(slot, GRAVEYARD_COLS)
    x_mm = GRAVEYARD_FIRST_X + col * GRAVEYARD_STEP_X
    row_y = (GRAVEYARD_ROW1_Y, GRAVEYARD_ROW2_Y, GRAVEYARD_ROW3_Y)
    y_mm = row_y[row] if GRAVEYARD_SIDE == "back" else (
        SETTINGS.board_origin_y_mm - SETTINGS.board_border_y_mm
        - SETTINGS.graveyard_gap_y_mm - row * GRAVEYARD_STEP_Y
    )
    y_in_safe_range = (
        Y_MIN <= y_mm <= Y_MAX
        if GRAVEYARD_SIDE == "back" and row == GRAVEYARD_ROWS - 1
        else Y_MIN + radius <= y_mm <= Y_MAX - radius
    )
    if not (X_MIN + radius <= x_mm <= X_MAX - radius and y_in_safe_range):
        raise ValueError(f"cap{slot} ({x_mm:.1f}, {y_mm:.1f}) supera el margen seguro del cementerio")
    return round(x_mm, 2), round(y_mm, 2)

def resolve_point(label: str, args: argparse.Namespace) -> tuple[float, float]:
    s = label.strip().lower()
    if s.startswith("cap"):
        idx = s[3:]
        if not (idx.isascii() and idx.isdigit()):
            raise ValueError(
                f"Hueco invalido: '{label}' (usa cap0..cap{GRAVEYARD_CAPTURE_CAPACITY - 1})"
            )
        slot = int(idx)
        if not 0 <= slot < GRAVEYARD_CAPTURE_CAPACITY:
            raise ValueError(
                f"'{label}' no es un hueco de captura; cap28..cap30 estan reservados para coronaciones"
            )
        return graveyard_slot_xy(slot)
    if s in PROMOTION_RESERVE_SLOTS:
        return graveyard_slot_xy(PROMOTION_RESERVE_SLOTS[s])
    return square_to_xy(s, args.a1_x, args.a1_y, args.cell_x, args.cell_y, args.black)


def is_graveyard_point(label: str) -> bool:
    lowered = label.strip().lower()
    return lowered.startswith("cap") or lowered in PROMOTION_RESERVE_SLOTS


def resolve_z(label: str, args: argparse.Namespace) -> float:
    if is_graveyard_point(label):
        return SETTINGS.graveyard_z_mm if SETTINGS.graveyard_z_mm is not None else args.z_grab
    rank_index = int(label.strip().lower()[1]) - 1
    if args.black:
        rank_index = 7 - rank_index
    return args.z_grab + rank_index * SETTINGS.board_z_delta_rank8_mm / 7.0


def square_to_xy(
    sq: str,
    a1_x: float,
    a1_y: float,
    cell_x: float,
    cell_y: float,
    flip_black: bool = False,
) -> tuple[float, float]:
    s = sq.strip().lower()
    if len(s) != 2 or s[0] not in "abcdefgh" or s[1] not in "12345678":
        raise ValueError(f"Casilla invalida: '{sq}' (usa a1..h8)")
    file_idx = ord(s[0]) - ord("a")
    rank_idx = int(s[1]) - 1
    if flip_black:
        file_idx = 7 - file_idx
        rank_idx = 7 - rank_idx
    return a1_x + file_idx * cell_x, a1_y + rank_idx * cell_y


def check_xy(x: float, y: float, label: str) -> None:
    if not (X_MIN <= x <= X_MAX):
        raise ValueError(f"{label}: X={x:.2f} fuera de rango seguro [{X_MIN}, {X_MAX}]")
    if not (Y_MIN <= y <= Y_MAX):
        raise ValueError(f"{label}: Y={y:.2f} fuera de rango seguro [{Y_MIN}, {Y_MAX}]")


def check_z(z: float, z_min: float, label: str) -> None:
    if not (z_min <= z <= Z_MAX_SAFE):
        raise ValueError(f"{label}: Z={z:.2f} fuera de rango seguro [{z_min}, {Z_MAX_SAFE}]")


def moonraker_request(
    base_url: str,
    method: str,
    path: str,
    payload: dict | None = None,
    timeout: int = 60,
) -> dict:
    url = base_url.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HTTP {exc.code} en {path}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"No se pudo conectar a {base_url} ({exc.reason}). "
            "Prueba --url http://joel.local:7125 o revisa la red."
        ) from exc


def send_gcode(base_url: str, script: str) -> None:
    moonraker_request(base_url, "POST", "/printer/gcode/script", {"script": script})


def require_homed_axes(base_url: str) -> None:
    info = moonraker_request(base_url, "GET", "/printer/info")
    response = moonraker_request(base_url, "GET", "/printer/objects/query?toolhead")
    status = response["result"]["status"]["toolhead"]
    homed_axes = status.get("homed_axes", "")
    if info["result"]["state"] != "ready":
        raise RuntimeError(f"Klipper is not ready: {info['result']['state_message']}")
    if not isinstance(homed_axes, str) or not set("xyz").issubset(homed_axes):
        raise RuntimeError(
            "Physical test blocked: XYZ coordinates are not initialized. "
            "Use the staged manual calibration procedure; do not home X automatically."
        )


def run_steps(
    steps: list[tuple[str, list[str]]],
    url: str,
    send: bool,
    step_mode: bool,
    confirm: bool = True,
) -> None:
    if not send:
        print("=== MODO SIMULACION (dry-run) — no se envia nada a la impresora ===")
        for i, (label, cmds) in enumerate(steps, 1):
            print(f"[{i}] {label}")
            for cmd in cmds:
                print(f"    {cmd}")
        print(
            "\nEl plan respeta los limites numericos configurados; esto no valida "
            "el espacio fisico ni la calibracion."
        )
        print(
            "El movimiento requiere --send --step, MAGIC_MOTION_CALIBRATED=1, "
            "XYZ inicializados y confirmacion."
        )
        return

    if not step_mode:
        raise RuntimeError("Physical tests must use --step so each movement can be checked separately")
    if not SETTINGS.motion_calibrated:
        raise RuntimeError(
            "Physical transfer blocked until the geometry has been calibrated "
            "and MAGIC_MOTION_CALIBRATED=1"
        )
    require_homed_axes(url)

    if confirm:
        print("ATENCION: Asegurate de que X/Y/Z estan referenciados (SET_KINEMATIC_POSITION),")
        print("que la horquilla no toca la caja y ten a mano EMERGENCY STOP en Mainsail.")
        ans = input("¿Continuar y enviar movimientos a " + url + "? [s/N]: ").strip().lower()
        if ans not in ("s", "si", "y", "yes"):
            print("Cancelado.")
            return

    for i, (label, cmds) in enumerate(steps, 1):
        print(f"\n[{i}/{len(steps)}] {label}")
        if step_mode:
            input("    Pulsa Enter para ejecutar (Ctrl+C para abortar)...")
        for cmd in cmds:
            print(f"    -> {cmd}")
            send_gcode(url, cmd)
        print("    [OK]")


def print_table(a1_x: float, a1_y: float, cell_x: float, cell_y: float, slide_y: float, flip_black: bool) -> None:
    print(f"Centros de casilla (a1=({a1_x:.2f}, {a1_y:.2f}), paso=({cell_x:.2f}, {cell_y:.2f}) mm"
          f"{', vista NEGRAS 180°' if flip_black else ''}):\n")
    header = "      " + " ".join(f"     {col}     " for col in "abcdefgh")
    print(header)
    for rank in range(8, 0, -1):
        row_cells = []
        for col in "abcdefgh":
            x, y = square_to_xy(f"{col}{rank}", a1_x, a1_y, cell_x, cell_y, flip_black)
            row_cells.append(f"{x:5.1f},{y:5.1f}")
        print(f"  {rank}   " + " ".join(row_cells))

    a1x, a1y = square_to_xy("a1", a1_x, a1_y, cell_x, cell_y, False)
    h8x, h8y = square_to_xy("h8", a1_x, a1_y, cell_x, cell_y, False)
    print(f"\nRango X centros: {a1x:.2f} .. {h8x:.2f} mm  (limite seguro: {X_MIN:.0f} .. {X_MAX:.0f})")
    print(f"Rango Y centros: {a1y:.2f} .. {h8y:.2f} mm  (con suelta -{slide_y:.1f} mm: {a1y - slide_y:.2f} .. {h8y:.2f})")
    print(f"Margen lateral X: izq={a1x - X_MIN:.2f} mm | der={X_MAX - h8x:.2f} mm")


def build_move_steps(
    src: str,
    dst: str,
    args: argparse.Namespace,
) -> list[tuple[str, list[str]]]:
    if src.lower() == dst.lower():
        raise ValueError("Origen y destino son la misma casilla.")
    origin_z = resolve_z(src, args)
    dest_z = resolve_z(dst, args)
    z_min = args.z_board
    if not (args.z_travel > max(origin_z, dest_z) >= z_min and min(origin_z, dest_z) >= z_min):
        raise ValueError(
            f"Alturas invalidas: z_travel ({args.z_travel}) debe superar "
            f"Z origen/destino ({origin_z}, {dest_z}) >= z_board ({z_min})"
        )
    origin_machine_z = origin_z + SETTINGS.tool_offset_z_mm
    dest_machine_z = dest_z + SETTINGS.tool_offset_z_mm
    travel_machine_z = args.z_travel + SETTINGS.tool_offset_z_mm
    lift_machine_z = max(
        args.z_travel, origin_z + SETTINGS.z_lift_after_pick_mm
    ) + SETTINGS.tool_offset_z_mm
    check_z(origin_machine_z, Z_MIN, "Z_ORIGIN")
    check_z(dest_machine_z, Z_MIN, "Z_DESTINATION")
    check_z(travel_machine_z, Z_MIN, "Z_TRAVEL")
    check_z(lift_machine_z, Z_MIN, "Z_LIFT")

    ox, oy = resolve_point(src, args)
    dx, dy = resolve_point(dst, args)
    approach = args.approach
    retreat = args.slide_y
    approach_direction = (
        -1 if SETTINGS.graveyard_side == "back" else 1
    ) if is_graveyard_point(src) else -1
    retreat_direction = (
        -1 if SETTINGS.graveyard_side == "back" else 1
    ) if is_graveyard_point(dst) else -1

    check_xy(ox, oy + approach_direction * approach, f"Aproximacion {src}")
    check_xy(ox, oy, f"Origen {src}")
    check_xy(dx, dy, f"Destino {dst}")
    check_xy(dx, dy + retreat_direction * retreat, f"Retirada {dst}")

    return [
        ("Modo absoluto", ["G90"]),
        (f"Subir a Z viaje ({travel_machine_z:.2f} mm)",
         [f"G1 Z{travel_machine_z:.2f} F{Z_UP_EMPTY_FEED}", "M400"]),
        (f"Colocar frente a {src.upper()} ({ox:.2f}, {oy + approach_direction * approach:.2f})",
         [f"G1 X{ox:.2f} Y{oy + approach_direction * approach:.2f} F{XY_TRAVEL_FEED}", "M400"]),
        (f"Bajar al cuello en origen ({origin_machine_z:.2f} mm)",
         [f"G1 Z{origin_machine_z:.2f} F{Z_DOWN_FEED}", "M400"]),
        (f"Abrazar {src.upper()} ({ox:.2f}, {oy:.2f})",
         [f"G1 X{ox:.2f} Y{oy:.2f} F{XY_APPROACH_FEED}", "M400"]),
        (f"Levantar pieza ({lift_machine_z:.2f} mm)",
         [f"G1 Z{lift_machine_z:.2f} F{Z_UP_PIECE_FEED}", "M400"]),
        (f"Viajar sobre {dst.upper()} ({dx:.2f}, {dy:.2f})",
         [f"G1 X{dx:.2f} Y{dy:.2f} F{XY_TRAVEL_FEED}", "M400"]),
        (f"Apoyar pieza en destino ({dest_machine_z:.2f} mm)",
         [f"G1 Z{dest_machine_z:.2f} F{Z_DOWN_FEED}", "M400"]),
        (f"Soltar rapido ({retreat_direction * retreat:+.1f} mm) "
         f"({dx:.2f}, {dy + retreat_direction * retreat:.2f})",
         [f"G1 X{dx:.2f} Y{dy + retreat_direction * retreat:.2f} F{XY_RELEASE_FEED}", "M400"]),
        (f"Despejar arriba ({travel_machine_z:.2f} mm)",
         [f"G1 Z{travel_machine_z:.2f} F{Z_UP_EMPTY_FEED}", "M400"]),
    ]


def cmd_calibrate(vals: list[float], slide_y: float) -> None:
    ax, ay, hx, hy = vals
    cell_x = (hx - ax) / 7.0
    cell_y = (hy - ay) / 7.0
    if cell_x <= 0 or cell_y <= 0:
        raise ValueError("Comprueba el orden: primero centro de A1 (ax ay), luego centro de H8 (hx hy).")

    origin_x = round(ax - cell_x / 2.0, 6)
    if origin_x + round(cell_x, 6) / 2.0 < X_MIN:
        origin_x = round(origin_x + 0.000001, 6)
    origin_y = round(ay - cell_y / 2.0, 6)
    cell_avg = (cell_x + cell_y) / 2.0

    print("=== RESULTADO DE CALIBRACION (2 puntos: A1 y H8) ===")
    print(f"Paso medido en X: {cell_x:.3f} mm | Paso medido en Y: {cell_y:.3f} mm")
    if abs(cell_x - cell_y) > 0.5:
        print("AVISO: X e Y difieren mas de 0.5 mm; se conservaran ambos pasos por separado.")
    print(f"A1_CENTER_X = {ax:.2f}")
    print(f"A1_CENTER_Y = {ay:.2f}")
    print(f"CELL_SIZE_MM = {cell_avg:.3f}")
    print("\nLimites fisicos con esta calibracion:")
    check_xy(ax, ay - slide_y, "Retirada A1")
    check_xy(hx, hy, "Centro H8")
    print(f"  OK: centros X=[{ax:.2f}..{hx:.2f}], Y=[{ay:.2f}..{hy:.2f}], retirada A1 Y={ay - slide_y:.2f}")

    print("\nEquivalente para calibracion_pinza.env (calibrando directamente con la horquilla):")
    print("# MAGIC_CELL_SIZE_MM is the legacy X fallback; the axis-specific values override it.")
    print(f"MAGIC_CELL_SIZE_MM={cell_x:.6f}")
    print(f"MAGIC_CELL_SIZE_X_MM={cell_x:.6f}")
    print(f"MAGIC_CELL_SIZE_Y_MM={cell_y:.6f}")
    print(f"MAGIC_BOARD_ORIGIN_X_MM={origin_x:.6f}")
    print(f"MAGIC_BOARD_ORIGIN_Y_MM={origin_y:.6f}")
    print(f"MAGIC_BOARD_Z_DELTA_RANK8_MM={SETTINGS.board_z_delta_rank8_mm:.2f}")
    print(f"MAGIC_GRAVEYARD_COLUMNS={SETTINGS.graveyard_columns}")
    print(f"MAGIC_GRAVEYARD_ROWS={SETTINGS.graveyard_rows}")
    print(f"MAGIC_GRAVEYARD_FIRST_X_MM={SETTINGS.graveyard_first_x_mm:.1f}")
    print(f"MAGIC_GRAVEYARD_STEP_X_MM={SETTINGS.graveyard_step_x_mm:.1f}")
    print(f"MAGIC_GRAVEYARD_GAP_Y_MM={SETTINGS.graveyard_gap_y_mm:.6f}")
    print(f"MAGIC_GRAVEYARD_STEP_Y_MM={SETTINGS.graveyard_step_y_mm:.1f}")
    print(f"MAGIC_GRAVEYARD_ROW1_Y_MM={SETTINGS.graveyard_row1_y_mm:.1f}")
    print(f"MAGIC_GRAVEYARD_ROW2_Y_MM={SETTINGS.graveyard_row2_y_mm:.1f}")
    print(f"MAGIC_GRAVEYARD_ROW3_Y_MM={SETTINGS.graveyard_row3_y_mm:.1f}")
    if SETTINGS.graveyard_z_mm is not None:
        print(f"MAGIC_GRAVEYARD_Z_MM={SETTINGS.graveyard_z_mm:.2f}")
    print(f"MAGIC_Z_GRAB_HEIGHT={SETTINGS.effective_z_grab_height:.2f}")
    print(f"MAGIC_Z_TRAVEL_SAFE={SETTINGS.z_travel_safe:.2f}")
    print(f"MAGIC_Z_LIFT_AFTER_PICK_MM={SETTINGS.z_lift_after_pick_mm:.2f}")
    print("MAGIC_TOOL_OFFSET_X=0.0")
    print("MAGIC_TOOL_OFFSET_Y=0.0")
    print(f"MAGIC_FORK_RELEASE_RETREAT_Y_MM={slide_y:.1f}")
    print(f"MAGIC_FORK_XY_RELEASE_FEEDRATE={SETTINGS.fork_xy_release_feedrate}")


def main() -> None:
    from scripts._env import load_local_env
    import server_python.config as config_module

    try:
        load_local_env(str(ROOT / ".env"))
    except FileNotFoundError:
        pass
    try:
        # Hardware-only overrides stay independent from shared server credentials.
        load_local_env(str(ROOT / "calibracion_pinza.env"), override=True)
    except FileNotFoundError:
        pass
    configure(importlib.reload(config_module).Settings())

    p = argparse.ArgumentParser(description="Pruebas seguras de horquilla contra Klipper/Moonraker.")
    p.add_argument("--url", default=MOONRAKER_URL, help="URL de Moonraker/Mainsail")
    p.add_argument("--send", action="store_true",
                   help="Enviar G-code; requiere calibración, --step y XYZ inicializados")
    p.add_argument("--step", action="store_true", help="Obligatorio al enviar: confirmar cada movimiento")
    p.add_argument("--black", action="store_true", help="Rotar coordenadas 180° (jugar con negras)")
    p.add_argument("--a1-x", type=float, default=A1_CENTER_X)
    p.add_argument("--a1-y", type=float, default=A1_CENTER_Y)
    p.add_argument("--cell-x", type=float, default=CELL_X_MM)
    p.add_argument("--cell-y", type=float, default=CELL_Y_MM)
    p.add_argument("--z-board", type=float, default=Z_BOARD_SURFACE)
    p.add_argument("--z-grab", type=float, default=Z_GRAB)
    p.add_argument("--z-travel", type=float, default=Z_TRAVEL)
    p.add_argument("--slide-y", type=float, default=FORK_SLIDE_Y)
    p.add_argument("--approach", type=float, default=FORK_APPROACH_Y)

    act = p.add_mutually_exclusive_group(required=True)
    act.add_argument("--table", action="store_true", help="Mostrar la matriz 8x8 de centros")
    act.add_argument("--check", action="store_true", help="Comprobar conexion y posicion actual (solo lectura)")
    act.add_argument("--set-pos", nargs=3, type=float, metavar=("X", "Y", "Z"),
                     help="Fijar SET_KINEMATIC_POSITION (no mueve motores)")
    act.add_argument("--hover", metavar="CASILLA", help="Subir a Z viaje y centrarse encima de una casilla")
    act.add_argument("--move", nargs=2, metavar=("ORIGEN", "DESTINO"), help="Coger, mover y soltar una pieza")
    act.add_argument("--calibrate", nargs=4, type=float, metavar=("A1_X", "A1_Y", "H8_X", "H8_Y"),
                     help="Calcular paso real y valores para .env a partir de los centros de A1 y H8")
    act.add_argument("--anchor-a1", action="store_true",
                     help="Estimar todo desde la torre cogida en A1, soltar medio cuadrado y aparcar arriba en centro/max-Y")
    p.add_argument("--anchor-pos", nargs=3, type=float, metavar=("X", "Y", "Z"),
                   help="Coordenadas explicitas de A1 para --anchor-a1 (si se omite, lee toolhead.position)")
    p.add_argument("--set-kinematic-a1", action="store_true",
                   help="Con --anchor-a1 --anchor-pos --send, ejecuta SET_KINEMATIC_POSITION antes de soltar")
    args = p.parse_args()

    try:
        if args.table:
            print_table(args.a1_x, args.a1_y, args.cell_x, args.cell_y, args.slide_y, args.black)
        elif args.check:
            info = moonraker_request(args.url, "GET", "/printer/info")
            th = moonraker_request(args.url, "GET", "/printer/objects/query?toolhead")
            status = th["result"]["status"]["toolhead"]
            pos = status["position"]
            print(f"Estado Klipper: {info['result']['state']} ({info['result']['state_message']})")
            print(f"Ejes referenciados: '{status['homed_axes']}'")
            print(f"Posicion actual: X={pos[0]:.2f}, Y={pos[1]:.2f}, Z={pos[2]:.3f}")
        elif args.set_pos:
            x, y, z = args.set_pos
            check_xy(x, y, "SET_KINEMATIC_POSITION")
            check_z(z, Z_MIN, "SET_KINEMATIC_POSITION Z")
            steps = [("Fijar posicion sin mover motores", [
                "BED_MESH_CLEAR",
                "SET_GCODE_OFFSET Z=0",
                "G90",
                f"SET_KINEMATIC_POSITION X={x:.2f} Y={y:.2f} Z={z:.2f}",
            ])]
            if args.send:
                print("Esto no mueve motores, pero cambia el marco de coordenadas de Klipper.")
                print("Hazlo solo si has colocado físicamente la horquilla en ese punto medido.")
                if input("Escribe SET para confirmar: ").strip() != "SET":
                    print("Cancelado.")
                    return
                for _, commands in steps:
                    for command in commands:
                        send_gcode(args.url, command)
                        print(f"    -> {command}")
            else:
                run_steps(steps, args.url, send=False, step_mode=False, confirm=False)
        elif args.hover:
            x, y = resolve_point(args.hover, args)
            check_xy(x, y, f"Hover {args.hover}")
            travel_machine_z = args.z_travel + SETTINGS.tool_offset_z_mm
            check_z(travel_machine_z, Z_MIN, "Z_TRAVEL")
            steps = [
                ("Modo absoluto", ["G90"]),
                (f"Subir a Z viaje ({travel_machine_z:.2f} mm)",
                 [f"G1 Z{travel_machine_z:.2f} F{Z_UP_EMPTY_FEED}", "M400"]),
                (f"Situarse sobre {args.hover.upper()} ({x:.2f}, {y:.2f})",
                 [f"G1 X{x:.2f} Y{y:.2f} F{XY_TRAVEL_FEED}", "M400"]),
            ]
            run_steps(steps, args.url, args.send, args.step)
        elif args.move:
            steps = build_move_steps(args.move[0], args.move[1], args)
            run_steps(steps, args.url, args.send, args.step)
        elif args.calibrate:
            cmd_calibrate(args.calibrate, args.slide_y)
        elif args.anchor_a1:
            if args.anchor_pos is not None:
                a1_x, a1_y, a1_z = args.anchor_pos
            elif args.send:
                th = moonraker_request(args.url, "GET", "/printer/objects/query?toolhead")
                pos = th["result"]["status"]["toolhead"]["position"]
                a1_x = float(pos[0]) + SETTINGS.tool_offset_x
                a1_y = float(pos[1]) + SETTINGS.tool_offset_y
                a1_z = float(pos[2]) - SETTINGS.tool_offset_z_mm
            else:
                a1_x, a1_y, a1_z = args.a1_x, args.a1_y, args.z_grab
            anchored = derive_settings_from_a1(SETTINGS, a1_x, a1_y, a1_z)
            half_y = anchored.fork_release_retreat_y_mm
            retreat_y = a1_y - half_y
            print(f"=== ANCLAJE DINAMICO DESDE A1 ({a1_x:.2f}, {a1_y:.2f}, Z={a1_z:.2f}) ===")
            print(f"  Retirada medio cuadrado: {half_y:.2f} mm -> Y={retreat_y:.2f} mm")
            print(f"  Z viaje/aparcado: {anchored.vision_park_z_mm:.2f} mm (a1_z + {anchored.z_lift_after_pick_mm:.1f})")
            print(f"  Aparcado (centro X, max Y): ({anchored.park_x_mm:.2f}, {anchored.vision_park_y_mm:.2f}) mm")
            print(f"  Cementerio X inicio={anchored.graveyard_first_x_mm:.2f}, filas Y="
                  f"({anchored.graveyard_row1_y_mm:.1f}, {anchored.graveyard_row2_y_mm:.1f}, "
                  f"{anchored.graveyard_row3_y_mm:.1f}), Z={anchored.graveyard_z_mm:.2f} mm")
            steps = []
            if args.set_kinematic_a1:
                if args.anchor_pos is None:
                    raise ValueError("--set-kinematic-a1 requiere --anchor-pos X Y Z")
                steps.append(("Fijar referencia A1 (SET_KINEMATIC_POSITION)", [
                    "BED_MESH_CLEAR",
                    "SET_GCODE_OFFSET Z=0",
                    "G90",
                    f"SET_KINEMATIC_POSITION X={a1_x - anchored.tool_offset_x:.2f} "
                    f"Y={a1_y - anchored.tool_offset_y:.2f} "
                    f"Z={a1_z + anchored.tool_offset_z_mm:.2f}",
                ]))
            steps.extend([
                ("Modo absoluto", ["G21", "G90"]),
                (f"Soltar torre de A1 medio cuadrado (-{half_y:.2f} mm -> Y={retreat_y:.2f})",
                 [f"G1 X{a1_x - anchored.tool_offset_x:.2f} "
                  f"Y{retreat_y - anchored.tool_offset_y:.2f} "
                  f"F{anchored.fork_xy_release_feedrate}", "M400"]),
                (f"Subir a Z viaje ({anchored.vision_park_z_mm:.2f} mm)",
                 [f"G1 Z{anchored.vision_park_z_mm + anchored.tool_offset_z_mm:.2f} "
                  f"F{anchored.fork_z_up_empty_feedrate}", "M400"]),
                (f"Aparcar arriba centro/max-Y ({anchored.park_x_mm:.2f}, {anchored.vision_park_y_mm:.2f})",
                 [f"G1 X{anchored.park_x_mm - anchored.tool_offset_x:.2f} "
                  f"Y{anchored.vision_park_y_mm - anchored.tool_offset_y:.2f} "
                  f"F{anchored.fork_xy_travel_feedrate}", "M400"]),
            ])
            run_steps(steps, args.url, args.send, args.step)
    except (ValueError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
