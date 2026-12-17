import getpass
import json
import ssl
import sys
import threading
import time
from pathlib import Path
import paho.mqtt.client as mqtt

HOST = "158.158.16.159"
PORT = 8883
USER = "board_01"
CA_FILE = str(Path("certs/ca.crt").resolve())

password = getpass.getpass(f"Contrasena MQTT para {USER} ({HOST}:{PORT}): ")
if not password:
    sys.exit("Cancelado: contrasena vacia.")

done_match = threading.Event()
done_bot_move = threading.Event()
done_draw = threading.Event()
done_game_over = threading.Event()

state = {
    "connected": False,
    "game_id": None,
    "echo_seen": False,
    "bot_move": None,
    "draw_event": None,
    "game_over": None,
}

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        state["connected"] = True
        print(f"[OK] Conectado a MQTT TLS {HOST}:{PORT} como {USER}")
        client.subscribe(f"magic/v2/board/{USER}/match_start", qos=1)
        client.subscribe("magic/v2/games/+/moves/#", qos=1)
        client.subscribe("magic/v2/games/+/events", qos=1)
    else:
        print(f"[ERR] Error de conexion MQTT: rc={rc}")

def on_message(client, userdata, msg):
    topic = msg.topic
    try:
        data = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        print(f"[WARN] Payload no JSON en {topic}: {msg.payload!r}")
        return

    if topic == f"magic/v2/board/{USER}/match_start":
        state["game_id"] = data.get("game_id")
        print(f"[OK] match_start -> game_id={state['game_id']} color={data.get('your_color')} rival={data.get('opponent_name')}")
        done_match.set()
        return

    gid = state["game_id"]
    if not gid or f"/games/{gid}/" not in topic:
        return

    parts = topic.split("/")
    if len(parts) >= 6 and parts[4] == "moves":
        sender = parts[5]
        if sender == USER:
            state["echo_seen"] = True
            print(f"[OK] Eco propio recibido en {topic} (filtrado correctamente)")
            return
        state["bot_move"] = data
        print(f"[OK] Jugada del rival ({sender}) recibida: uci={data.get('uci') or data}")
        done_bot_move.set()
        return

    if topic.endswith("/events"):
        ev = data.get("event_type")
        print(f"[EV] {topic} -> {data}")
        if ev in ("draw_declined", "draw_offer", "draw_cancelled"):
            state["draw_event"] = data
            done_draw.set()
        elif ev == "game_over":
            state["game_over"] = data
            done_draw.set()
            done_game_over.set()

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"mc-test-{USER}-{int(time.time())}")
client.username_pw_set(USER, password)
client.tls_set(ca_certs=CA_FILE, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
client.on_connect = on_connect
client.on_message = on_message

client.connect(HOST, PORT, keepalive=60)
client.loop_start()

for _ in range(20):
    if state["connected"]:
        break
    time.sleep(0.25)

if not state["connected"]:
    client.loop_stop()
    sys.exit("[FAIL] No se pudo conectar al broker MQTT TLS.")

time.sleep(0.5)

print("[..] Enviando lobby/bot (sf_1000, white)...")
client.publish("magic/v2/lobby/bot", json.dumps({
    "board_id": USER,
    "player_name": "TestMQTT",
    "bot_level": "sf_1000",
    "color": "white",
    "time_control_sec": 600,
}), qos=1)

if not done_match.wait(10):
    client.disconnect()
    client.loop_stop()
    sys.exit("[FAIL] No llego match_start en 10s.")

gid = state["game_id"]
time.sleep(0.5)

print(f"[..] Enviando jugada e2e4 en game_id={gid}...")
client.publish(f"magic/v2/games/{gid}/moves/{USER}/1", json.dumps({"uci": "e2e4"}), qos=1)

if not done_bot_move.wait(15):
    print("[WARN] No llego jugada del bot en 15s (revisa logs del servidor).")

print("[..] Probando draw/offer...")
client.publish(f"magic/v2/games/{gid}/draw/offer", json.dumps({"board_id": USER}), qos=1)
if not done_draw.wait(8):
    print("[WARN] No llego respuesta a draw/offer en 8s.")

if not done_game_over.is_set():
    print("[..] Enviando resign...")
    client.publish(f"magic/v2/games/{gid}/resign", json.dumps({"board_id": USER}), qos=1)
    if not done_game_over.wait(8):
        print("[WARN] No llego game_over tras resign en 8s.")

client.disconnect()
client.loop_stop()

print("\n=== RESUMEN ===")
print("match_start :", bool(state["game_id"]))
print("eco propio  :", state["echo_seen"])
print("bot_move    :", bool(state["bot_move"]))
print("draw_event  :", bool(state["draw_event"]))
print("game_over   :", bool(state["game_over"]))
