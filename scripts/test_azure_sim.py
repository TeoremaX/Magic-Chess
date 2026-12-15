from pathlib import Path
import os
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

env_file = ROOT / ".env"
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from server_python.azure_adapter import AzureRemoteAdapter

assigned = {}
received_moves = []

def make_callbacks(name: str):
    def on_start(match_id: str, color: str, time_sec: int):
        print(f"[{name}] Partida {match_id} asignada -> Color: {color.upper()} ({time_sec}s)")
        assigned[name] = (match_id, color)

    def on_move(uci: str):
        print(f"[{name}] Jugada recibida del rival: {uci}")
        received_moves.append((name, uci))

    return on_start, on_move

joel = AzureRemoteAdapter("board_joel_test", *make_callbacks("JOEL"))
compi = AzureRemoteAdapter("board_compi_test", *make_callbacks("COMPI"))

joel.connect()
compi.connect()
time.sleep(1.0)

print("Buscando partida en Azure...")
joel.find_match()
time.sleep(0.3)
compi.find_match()

for _ in range(20):
    if len(assigned) == 2:
        break
    time.sleep(0.25)

assert len(assigned) == 2, "Timeout esperando emparejamiento desde Azure"

white_board = joel if assigned["JOEL"][1] == "white" else compi
white_board.send_move("e2e4", "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
time.sleep(1.0)

assert len(received_moves) == 1 and received_moves[0][1] == "e2e4", "No llegó la jugada al rival"
print("OK: Emparejamiento aleatorio y sincronización de jugadas verificados en Azure.")

joel.disconnect()
compi.disconnect()