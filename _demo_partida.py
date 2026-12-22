import json, os, sys, urllib.request
from scripts._env import load_local_env

load_local_env()
load_local_env("calibracion_pinza.env", override=True)

assert os.getenv("MAGIC_MOTION_CALIBRATED") == "1", "MAGIC_MOTION_CALIBRATED != 1 en calibracion_pinza.env"

base_url = os.environ["MAGIC_MOONRAKER_URL"].rstrip("/")
ox = float(os.environ["MAGIC_BOARD_ORIGIN_X_MM"])
oy = float(os.environ["MAGIC_BOARD_ORIGIN_Y_MM"])
cx = float(os.environ["MAGIC_CELL_SIZE_X_MM"])
cy = float(os.environ["MAGIC_CELL_SIZE_Y_MM"])
z_grab = float(os.environ["MAGIC_Z_GRAB_HEIGHT"])
z_delta = float(os.environ["MAGIC_BOARD_Z_DELTA_RANK8_MM"])
z_safe = float(os.environ["MAGIC_Z_TRAVEL_SAFE"])
gy_x = float(os.environ["MAGIC_GRAVEYARD_FIRST_X_MM"])
gy_step_x = float(os.environ.get("MAGIC_GRAVEYARD_STEP_X_MM", "18.0"))
gy_y = float(os.environ["MAGIC_GRAVEYARD_ROW1_Y_MM"])
gy_z = float(os.environ["MAGIC_GRAVEYARD_Z_MM"])
app = float(os.environ["MAGIC_FORK_APPROACH_MM"])
rel = float(os.environ["MAGIC_FORK_RELEASE_RETREAT_Y_MM"])
park_x = float(os.environ.get("MAGIC_PARK_X_MM", "7.7"))
park_y = min(max(float(os.environ.get("MAGIC_PARK_Y_MM", "0.0")), 0.0), 295.0)
f_trav = int(os.environ["MAGIC_FORK_XY_TRAVEL_FEEDRATE"])
f_app = int(os.environ["MAGIC_FORK_XY_APPROACH_FEEDRATE"])
f_rel = int(os.environ["MAGIC_FORK_XY_RELEASE_FEEDRATE"])
f_up_p = int(os.environ["MAGIC_FORK_Z_UP_PIECE_FEEDRATE"])
f_up_e = int(os.environ["MAGIC_FORK_Z_UP_EMPTY_FEEDRATE"])
f_dn = int(os.environ["MAGIC_FORK_Z_DOWN_FEEDRATE"])

assert app > 0 and rel > 0, "APPROACH y RETREAT deben ser > 0"

def sq(name):
    col = ord(name[0]) - ord("a")
    row = int(name[1]) - 1
    return (ox + (col + 0.5) * cx, oy + (row + 0.5) * cy, z_grab + z_delta * (row / 7.0))

def slot(idx):
    return (gy_x + idx * gy_step_x, gy_y, gy_z)

a1 = sq("a1")

# Apertura Escocesa: 1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Bc5 5. Be3 Qf6
MOVES = [
    ("1.   e2e4  (peon; detras Rey e1)",               [("e2", sq("e2"), "e4", sq("e4"))]),
    ("1... e7e5  (peon; detras peon e4 al soltar)",    [("e7", sq("e7"), "e5", sq("e5"))]),
    ("2.   g1f3  (caballo; detras peon f2 al soltar)", [("g1", sq("g1"), "f3", sq("f3"))]),
    ("2... b8c6  (caballo; detras peon b7 al coger)",  [("b8", sq("b8"), "c6", sq("c6"))]),
    ("3.   d2d4  (peon; detras Dama d1)",              [("d2", sq("d2"), "d4", sq("d4"))]),
    ("3... e5xd4 (CAPTURA 1: d4->SLOT0, e5->d4)",      [("d4", sq("d4"), "SLOT0", slot(0)),
                                                        ("e5", sq("e5"), "d4", sq("d4"))]),
    ("4.   f3xd4 (CAPTURA 2: d4->SLOT1, f3->d4)",      [("d4", sq("d4"), "SLOT1", slot(1)),
                                                        ("f3", sq("f3"), "d4", sq("d4"))]),
    ("4... f8c5  (alfil; detras peon f7 al coger)",    [("f8", sq("f8"), "c5", sq("c5"))]),
    ("5.   c1e3  (alfil; entrada en fila 1)",          [("c1", sq("c1"), "e3", sq("e3"))]),
    ("5... d8f6  (dama; detras peon d7 al coger)",     [("d8", sq("d8"), "f6", sq("f6"))]),
]

def check_pt(name, p):
    x, y, z = p
    assert 0.0 <= x <= 218.0, f"X fuera de rango en {name}: {x:.2f}"
    assert (y - app) >= 0.0 and (y - rel) >= 0.0 and y <= 300.0, f"Y fuera de rango en {name}: {y:.2f} (app={app}, rel={rel})"
    assert 0.0 <= z <= z_safe <= 350.0, f"Z fuera de rango en {name}: {z:.2f}"

check_pt("A1", a1)
for _, transfers in MOVES:
    for sn, sp, dn, dp in transfers:
        check_pt(sn, sp)
        check_pt(dn, dp)
assert 0.0 <= park_x <= 218.0 and 0.0 <= park_y <= 295.0, f"PARK fuera de rango: {(park_x, park_y)}"

def pick(p):
    return [
        f"G1 Z{z_safe:.2f} F{f_up_e}", "M400",
        f"G1 X{p[0]:.2f} Y{p[1]-app:.2f} F{f_trav}", "M400",
        f"G1 Z{p[2]:.2f} F{f_dn}", "M400",
        f"G1 X{p[0]:.2f} Y{p[1]:.2f} F{f_app}", "M400",
        f"G1 Z{z_safe:.2f} F{f_up_p}", "M400",
    ]

def drop(p):
    return [
        f"G1 X{p[0]:.2f} Y{p[1]:.2f} F{f_trav}", "M400",
        f"G1 Z{p[2]:.2f} F{f_dn}", "M400",
        f"G1 X{p[0]:.2f} Y{p[1]-rel:.2f} F{f_rel}", "M400",
        f"G1 Z{z_safe:.2f} F{f_up_e}", "M400",
    ]

def send(script):
    req = urllib.request.Request(
        base_url + "/printer/gcode/script",
        data=json.dumps({"script": script}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=120).read()

args = set(sys.argv[1:])
do_send = "--send" in args
do_step = "--step" in args
init_a1 = "--init-a1" in args

print(f"CONFIG: APP={app:.2f} | REL={rel:.2f} | Z_GRAB={z_grab:.2f} | Z_SAFE={z_safe:.2f} | GY_Z={gy_z:.2f}")
print(f"SLOT0={tuple(round(v,2) for v in slot(0))} | SLOT1={tuple(round(v,2) for v in slot(1))} | PARK=({park_x:.2f}, {park_y:.2f})")
if app > 9.5 or rel > 9.5:
    print("AVISO: APP/REL > 9.5 mm. Con las 32 piezas y la horquilla larga v6.2 chocara con la pieza de detras.")

try:
    q = urllib.request.urlopen(base_url + "/printer/objects/query?toolhead", timeout=10).read().decode("utf-8")
    st = json.loads(q)["result"]["status"]["toolhead"]
    pos = st["position"]
    print(f"Klipper: X={pos[0]:.2f} Y={pos[1]:.2f} Z={pos[2]:.3f} homed='{st['homed_axes']}'")
except Exception as exc:
    print(f"Aviso leyendo Klipper: {exc}")
    if do_send:
        raise

if init_a1:
    init_cmds = [
        "BED_MESH_CLEAR", "SET_GCODE_OFFSET Z=0", "G90",
        f"SET_KINEMATIC_POSITION X={a1[0]:.2f} Y={a1[1]:.2f} Z={a1[2]:.2f}",
        f"G1 X{a1[0]:.2f} Y{a1[1]-rel:.2f} F{f_rel}", "M400",
        f"G1 Z{z_safe:.2f} F{f_up_e}", "M400",
    ]
else:
    init_cmds = [
        "BED_MESH_CLEAR", "SET_GCODE_OFFSET Z=0", "G90",
        f"G1 Z{z_safe:.2f} F{f_up_e}", "M400",
    ]

print("\nPlan de partida (10 medios movimientos, 12 traslados):")
for label, transfers in MOVES:
    desc = " ; ".join(f"{sn}->({sp[0]:.1f},{sp[1]:.1f},{sp[2]:.1f}) => {dn}->({dp[0]:.1f},{dp[1]:.1f},{dp[2]:.1f})" for sn, sp, dn, dp in transfers)
    print(f"  {label:<48} | {desc}")

if not do_send:
    print("\n[DRY-RUN] Nada enviado. Si APP/REL y coordenadas estan bien:")
    print("  $partida | python - --send --step            (pausa antes de cada jugada)")
    print("  $partida | python - --send                   (toda seguida)")
    print("  (Anade --init-a1 si partes con la horquilla abrazando la torre en A1; suelta A1 y sube sin llevarsela)")
    raise SystemExit(0)

print("\nIniciando... (Emergency Stop a mano)")
if do_step:
    input("Enter para inicializar referencia / subir a Z_SAFE (Ctrl+C para cancelar)...")
send("\n".join(init_cmds))

for label, transfers in MOVES:
    print(f"\n-> {label}")
    if do_step:
        input("   Enter para ejecutar esta jugada (Ctrl+C para cancelar)...")
    cmds = []
    for _, sp, _, dp in transfers:
        cmds += pick(sp) + drop(dp)
    send("\n".join(cmds))

print(f"\n-> Aparcar en ({park_x:.2f}, {park_y:.2f}, {z_safe:.2f})")
send("\n".join([f"G1 Z{z_safe:.2f} F{f_up_e}", "M400", f"G1 X{park_x:.2f} Y{park_y:.2f} F{f_trav}", "M400"]))
print("DEMO COMPLETADA.")
