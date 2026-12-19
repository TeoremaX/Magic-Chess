"""Banco de pruebas en VS Code para la horquilla estatica (Klipper / Moonraker).

No modifica printer.cfg ni server_python/printer_driver.py.
Por defecto corre en modo simulacion (dry-run): solo imprime el G-code y valida limites.
Sus valores Y/Z son provisionales y no coinciden con todos los valores del servidor;
no uses --send hasta medir la caja y reconciliar la calibracion.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

# === CONEXION CON KLIPPER / MOONRAKER (Mainsail) ===
MOONRAKER_URL = "http://joel.local"  # o "http://joel.local:7125" si no pasa por nginx

# === TABLERO 22x22 cm (PROVISIONALES — calibrar con la caja puesta) ===
CELL_SIZE_MM = 27.5       # 220 / 8 mm por casilla
A1_CENTER_X = 12.75       # tablero centrado en X=0..218 -> a1=12.75, h8=205.25
A1_CENTER_Y = 18.0        # provisional: deja margen de sobra en -Y para soltar fila 1

# === ALTURAS Z EN MM (PROVISIONALES — medir con regla desde la cama) ===
Z_BOARD_SURFACE = 110.0   # ~100 mm caja + ~10 mm tablero sobresaliendo
Z_GRAB = 120.0            # provisional: Z_BOARD_SURFACE + altura hasta cuello
Z_TRAVEL = 160.0          # provisional: 110 + 30.45 (rey) + ~20 mm de despeje

# === HORQUILLA (static_fork) Y VELOCIDADES ===
FORK_SLIDE_Y = 12.0       # retroceso corto (-Y) para soltar sin chocar con la fila anterior
XY_TRAVEL_FEED = 1800     # 30 mm/s viajando con pieza
XY_APPROACH_FEED = 900    # 15 mm/s entrando a abrazar la pieza
XY_RELEASE_FEED = 3600    # 60 mm/s saliendo rapido para vencer friccion y soltar
Z_FEED = 300              # 5 mm/s subiendo y bajando

# === LIMITES DE SEGURIDAD ===
X_MIN, X_MAX = 0.0, 218.0 # recorrido util real confirmado con la horquilla montada
Y_MIN, Y_MAX = 0.0, 300.0
Z_MAX_SAFE = 380.0

# === CEMENTERIO (2 filas x 12 columnas detras de la fila 8) ===
GRAVEYARD_COLS = 12
GRAVEYARD_ROWS = 2
GRAVEYARD_CAPTURE_CAPACITY = 16
GRAVEYARD_FIRST_X = 10.0   # centrado en X=0..218 con paso 18 mm -> 10..208
GRAVEYARD_STEP_X = 18.0
GRAVEYARD_ROW1_Y = 238.0   # provisional: fila 8 (210.5) + 27.5 mm
GRAVEYARD_STEP_Y = 27.5    # mismo paso que casillas para librar el retroceso -12 mm
PROMOTION_RESERVE_SLOTS = {
    "reswq1": 16, "reswq2": 17, "reswr": 18, "reswn": 19,
    "resbq1": 20, "resbq2": 21, "resbr": 22, "resbn": 23,
}


def graveyard_slot_xy(slot: int) -> tuple[float, float]:
    max_slots = GRAVEYARD_COLS * GRAVEYARD_ROWS
    if not (0 <= slot < max_slots):
        raise ValueError(f"Hueco invalido: {slot} (rango 0..{max_slots - 1}; retirar a mano si se llena)")
    row, col = divmod(slot, GRAVEYARD_COLS)
    return (
        GRAVEYARD_FIRST_X + col * GRAVEYARD_STEP_X,
        GRAVEYARD_ROW1_Y + row * GRAVEYARD_STEP_Y,
    )

def resolve_point(label: str, args: argparse.Namespace) -> tuple[float, float]:
    s = label.strip().lower()
    if s.startswith("cap"):
        idx = s[3:]
        if not (idx.isascii() and idx.isdigit()):
            raise ValueError(f"Hueco invalido: '{label}' (usa cap0..cap15)")
        slot = int(idx)
        if not 0 <= slot < GRAVEYARD_CAPTURE_CAPACITY:
            raise ValueError(
                f"'{label}' no es un hueco de captura; cap16..cap23 estan reservados para coronaciones"
            )
        return graveyard_slot_xy(slot)
    if s in PROMOTION_RESERVE_SLOTS:
        return graveyard_slot_xy(PROMOTION_RESERVE_SLOTS[s])
    return square_to_xy(s, args.a1_x, args.a1_y, args.cell_x, args.cell_y, args.black)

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
        print("\nTodo dentro de limites seguros. Anade --send (y mejor --step) para ejecutarlo.")
        return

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
    z_min = args.z_board
    if not (args.z_travel > args.z_grab >= z_min):
        raise ValueError(
            f"Alturas invalidas: se requiere z_travel ({args.z_travel}) > "
            f"z_grab ({args.z_grab}) >= z_board ({z_min})"
        )
    check_z(args.z_grab, z_min, "Z_GRAB")
    check_z(args.z_travel, z_min, "Z_TRAVEL")

    ox, oy = resolve_point(src, args)
    dx, dy = resolve_point(dst, args)
    s = args.slide_y

    check_xy(ox, oy - s, f"Aproximacion {src}")
    check_xy(ox, oy, f"Origen {src}")
    check_xy(dx, dy, f"Destino {dst}")
    check_xy(dx, dy - s, f"Retirada {dst}")

    return [
        ("Modo absoluto", ["G90"]),
        (f"Subir a Z viaje ({args.z_travel:.2f} mm)", [f"G1 Z{args.z_travel:.2f} F{Z_FEED}", "M400"]),
        (f"Colocar frente a {src.upper()} ({ox:.2f}, {oy - s:.2f})",
         [f"G1 X{ox:.2f} Y{oy - s:.2f} F{XY_TRAVEL_FEED}", "M400"]),
        (f"Bajar al cuello ({args.z_grab:.2f} mm)", [f"G1 Z{args.z_grab:.2f} F{Z_FEED}", "M400"]),
        (f"Abrazar {src.upper()} ({ox:.2f}, {oy:.2f})",
         [f"G1 X{ox:.2f} Y{oy:.2f} F{XY_APPROACH_FEED}", "M400"]),
        (f"Levantar pieza ({args.z_travel:.2f} mm)", [f"G1 Z{args.z_travel:.2f} F{Z_FEED}", "M400"]),
        (f"Viajar sobre {dst.upper()} ({dx:.2f}, {dy:.2f})",
         [f"G1 X{dx:.2f} Y{dy:.2f} F{XY_TRAVEL_FEED}", "M400"]),
        (f"Apoyar pieza ({args.z_grab:.2f} mm)", [f"G1 Z{args.z_grab:.2f} F{Z_FEED}", "M400"]),
        (f"Soltar rapido -{s:.1f} mm ({dx:.2f}, {dy - s:.2f})",
         [f"G1 X{dx:.2f} Y{dy - s:.2f} F{XY_RELEASE_FEED}", "M400"]),
        (f"Despejar arriba ({args.z_travel:.2f} mm)", [f"G1 Z{args.z_travel:.2f} F{Z_FEED}", "M400"]),
    ]


def cmd_calibrate(vals: list[float], slide_y: float) -> None:
    ax, ay, hx, hy = vals
    cell_x = (hx - ax) / 7.0
    cell_y = (hy - ay) / 7.0
    if cell_x <= 0 or cell_y <= 0:
        raise ValueError("Comprueba el orden: primero centro de A1 (ax ay), luego centro de H8 (hx hy).")

    origin_x = ax - cell_x / 2.0
    origin_y = ay - cell_y / 2.0
    cell_avg = (cell_x + cell_y) / 2.0

    print("=== RESULTADO DE CALIBRACION (2 puntos: A1 y H8) ===")
    print(f"Paso medido en X: {cell_x:.3f} mm | Paso medido en Y: {cell_y:.3f} mm")
    if abs(cell_x - cell_y) > 0.5:
        print("AVISO: hay mas de 0.5 mm de diferencia entre X e Y; revisa si el tablero esta girado o mal medido.")
    print(f"A1_CENTER_X = {ax:.2f}")
    print(f"A1_CENTER_Y = {ay:.2f}")
    print(f"CELL_SIZE_MM = {cell_avg:.3f}")
    print("\nLimites fisicos con esta calibracion:")
    check_xy(ax, ay - slide_y, "Retirada A1")
    check_xy(hx, hy, "Centro H8")
    print(f"  OK: centros X=[{ax:.2f}..{hx:.2f}], Y=[{ay:.2f}..{hy:.2f}], retirada A1 Y={ay - slide_y:.2f}")

    print("\nEquivalente para server_python/config.py / .env (calibrando directamente con la horquilla):")
    print(f"MAGIC_CELL_SIZE_MM={cell_avg:.2f}")
    print(f"MAGIC_BOARD_ORIGIN_X_MM={origin_x:.2f}")
    print(f"MAGIC_BOARD_ORIGIN_Y_MM={origin_y:.2f}")
    print("MAGIC_TOOL_OFFSET_X=0.0")
    print("MAGIC_TOOL_OFFSET_Y=0.0")
    print(f"MAGIC_FORK_SLIDE_Y_MM={slide_y:.1f}")


def main() -> None:
    p = argparse.ArgumentParser(description="Pruebas seguras de horquilla contra Klipper/Moonraker.")
    p.add_argument("--url", default=MOONRAKER_URL, help="URL de Moonraker/Mainsail")
    p.add_argument("--send", action="store_true", help="Enviar G-code real (sin esto es simulacion)")
    p.add_argument("--step", action="store_true", help="Pedir Enter antes de cada paso")
    p.add_argument("--black", action="store_true", help="Rotar coordenadas 180° (jugar con negras)")
    p.add_argument("--a1-x", type=float, default=A1_CENTER_X)
    p.add_argument("--a1-y", type=float, default=A1_CENTER_Y)
    p.add_argument("--cell-x", type=float, default=CELL_SIZE_MM)
    p.add_argument("--cell-y", type=float, default=CELL_SIZE_MM)
    p.add_argument("--z-board", type=float, default=Z_BOARD_SURFACE)
    p.add_argument("--z-grab", type=float, default=Z_GRAB)
    p.add_argument("--z-travel", type=float, default=Z_TRAVEL)
    p.add_argument("--slide-y", type=float, default=FORK_SLIDE_Y)

    act = p.add_mutually_exclusive_group(required=True)
    act.add_argument("--table", action="store_true", help="Mostrar la matriz 8x8 de centros")
    act.add_argument("--check", action="store_true", help="Comprobar conexion y posicion actual (solo lectura)")
    act.add_argument("--set-pos", nargs=3, type=float, metavar=("X", "Y", "Z"),
                     help="Fijar SET_KINEMATIC_POSITION (no mueve motores)")
    act.add_argument("--hover", metavar="CASILLA", help="Subir a Z viaje y centrarse encima de una casilla")
    act.add_argument("--move", nargs=2, metavar=("ORIGEN", "DESTINO"), help="Coger, mover y soltar una pieza")
    act.add_argument("--calibrate", nargs=4, type=float, metavar=("A1_X", "A1_Y", "H8_X", "H8_Y"),
                     help="Calcular paso real y valores para .env a partir de los centros de A1 y H8")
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
            steps = [("Fijar posicion sin mover motores", [
                "BED_MESH_CLEAR",
                "SET_GCODE_OFFSET Z=0",
                "G90",
                f"SET_KINEMATIC_POSITION X={x:.2f} Y={y:.2f} Z={z:.2f}",
            ])]
            run_steps(steps, args.url, args.send, step_mode=False, confirm=False)
        elif args.hover:
            x, y = resolve_point(args.hover, args)
            check_xy(x, y, f"Hover {args.hover}")
            check_z(args.z_travel, args.z_board, "Z_TRAVEL")
            steps = [
                ("Modo absoluto", ["G90"]),
                (f"Subir a Z viaje ({args.z_travel:.2f} mm)", [f"G1 Z{args.z_travel:.2f} F{Z_FEED}", "M400"]),
                (f"Situarse sobre {args.hover.upper()} ({x:.2f}, {y:.2f})",
                 [f"G1 X{x:.2f} Y{y:.2f} F{XY_TRAVEL_FEED}", "M400"]),
            ]
            run_steps(steps, args.url, args.send, args.step)
        elif args.move:
            steps = build_move_steps(args.move[0], args.move[1], args)
            run_steps(steps, args.url, args.send, args.step)
        elif args.calibrate:
            cmd_calibrate(args.calibrate, args.slide_y)
    except (ValueError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()