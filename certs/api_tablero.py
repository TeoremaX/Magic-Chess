from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import ssl
import sys
import threading
import time
from pathlib import Path
import chess
import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server_python"))
from arbiter import ChessArbiter

# --- Configuración MQTT Azure (Protocolo magic/v2) ---
MQTT_HOST = os.getenv("MAGIC_MQTT_HOST", "158.158.9.156")
MQTT_PORT = int(os.getenv("MAGIC_MQTT_PORT", "8883"))
MQTT_USER = os.getenv("MAGIC_MQTT_USER", "board_02")
MQTT_PASS = os.getenv("MAGIC_MQTT_PASS", "TU_CONTRASENA_BOARD_02")
MQTT_CA   = os.getenv("MAGIC_MQTT_CA", str(Path(__file__).resolve().parent / "ca.crt"))

GAME_ID   = os.getenv("MAGIC_GAME_ID", "prueba-001")
MY_BOARD  = os.getenv("MAGIC_MY_BOARD", "board_02")
RIVAL_ID  = os.getenv("MAGIC_RIVAL_ID", "board_01")

TOPIC_PUB_BASE = f"magic/v2/games/{GAME_ID}/moves/{MY_BOARD}"
TOPIC_SUB_RIVAL = f"magic/v2/games/{GAME_ID}/moves/{RIVAL_ID}/+"

arbiter = ChessArbiter()
lock = threading.Lock()
mqtt_connected = False


def construir_payload_teo(board_antes: chess.Board, move: chess.Move, board_despues: chess.Board) -> dict:
    """Genera el JSON exacto con atomic_actions y game_context que espera el tablero de Teo."""
    from_sq = chess.square_name(move.from_square)
    to_sq = chess.square_name(move.to_square)

    moves_list = [{"from": from_sq, "to": to_sq}]
    removals = []

    # Enroque: añadir también el desplazamiento de la torre
    if board_antes.is_castling(move):
        rank = "1" if board_antes.turn == chess.WHITE else "8"
        if chess.square_file(move.to_square) == 6:  # Enroque corto (g1/g8)
            moves_list.append({"from": f"h{rank}", "to": f"f{rank}"})
        else:  # Enroque largo (c1/c8)
            moves_list.append({"from": f"a{rank}", "to": f"d{rank}"})

    # Captura normal o al paso
    if board_antes.is_en_passant(move):
        cap_sq = chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
        removals.append(chess.square_name(cap_sq))
    elif board_antes.is_capture(move):
        removals.append(to_sq)

    promo = chess.piece_symbol(move.promotion).lower() if move.promotion else None

    return {
        "event_type": "move",
        "timestamp": int(time.time()),
        "board_id": MY_BOARD,
        "atomic_actions": {
            "moves": moves_list,
            "removals": removals,
        },
        "game_context": {
            "is_castling": board_antes.is_castling(move),
            "is_en_passant": board_antes.is_en_passant(move),
            "promoted_to": promo,
            "is_check": board_despues.is_check(),
            "is_mate": board_despues.is_checkmate(),
        },
    }


def on_connect(client, userdata, flags, reason_code, properties=None):
    global mqtt_connected
    if reason_code == 0:
        mqtt_connected = True
        client.subscribe(TOPIC_SUB_RIVAL, qos=1)
        print(f"[MQTT] Conectado a Azure ({MQTT_HOST}:{MQTT_PORT}) | Suscrito a {TOPIC_SUB_RIVAL}")
    else:
        mqtt_connected = False
        print(f"[MQTT] Error de conexión: {reason_code}")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    global mqtt_connected
    mqtt_connected = False
    print(f"[MQTT] Desconectado ({reason_code})")


def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        if payload.get("event_type") != "move":
            return
        if payload.get("board_id") == MY_BOARD:
            return  # Ignorar eco propio

        actions = payload.get("atomic_actions", {})
        moves = actions.get("moves", [])
        if not moves:
            return

        # El primer movimiento atómico siempre es el del rey en enroque o la pieza movida
        first = moves[0]
        uci = f"{first['from']}{first['to']}".lower()
        promo = (payload.get("game_context") or {}).get("promoted_to")
        if promo:
            uci += str(promo).lower()

        with lock:
            # Evitar duplicados si reenvía el mismo movimiento
            if arbiter.board.move_stack and arbiter.board.move_stack[-1].uci() == uci:
                return
            res = arbiter.sync_external_move(uci)
            print(f"[MQTT <- {RIVAL_ID}] Jugada recibida y aplicada: {uci} | Nuevo turno: {res.get('turn')}")
    except Exception as e:
        print(f"[MQTT] Error procesando mensaje en {msg.topic}: {e}")


mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"magic-{MY_BOARD}")
mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
if os.path.exists(MQTT_CA):
    mqtt_client.tls_set(ca_certs=MQTT_CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
else:
    print(f"[AVISO] No se encontró {MQTT_CA}; verifica la ruta del certificado CA.")
mqtt_client.on_connect = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message = on_message


class BoardAPIHandler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/estado":
            with lock:
                moves = [m.uci() for m in arbiter.board.move_stack]
                self._send_json(200, {
                    "fen": arbiter.board.fen(),
                    "turn": "white" if arbiter.board.turn == chess.WHITE else "black",
                    "last_move": moves[-1] if moves else None,
                    "moves": moves,
                    "in_check": arbiter.board.is_check(),
                    "game_over": arbiter.board.is_game_over(),
                    "result": arbiter.board.result() if arbiter.board.is_game_over() else None,
                    "mqtt_connected": mqtt_connected,
                    "game_id": GAME_ID,
                    "board_id": MY_BOARD,
                })
        else:
            self._send_json(404, {"error": "Usa GET /estado o POST /jugada"})

    def do_POST(self) -> None:
        global arbiter
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self._send_json(400, {"error": "JSON inválido"})
            return

        with lock:
            if self.path == "/jugada":
                uci = (data.get("uci") or data.get("move") or "").strip().lower()
                publicar = data.get("publicar_mqtt", True)
                if not uci:
                    self._send_json(400, {"error": "Falta el campo 'uci' (ej. 'e7e5')"})
                    return
                try:
                    board_antes = arbiter.board.copy()
                    res = arbiter.sync_external_move(uci)
                    move_obj = arbiter.board.move_stack[-1]
                    ply_num = len(arbiter.board.move_stack)

                    mqtt_topic = None
                    if publicar and mqtt_connected:
                        payload_teo = construir_payload_teo(board_antes, move_obj, arbiter.board)
                        mqtt_topic = f"{TOPIC_PUB_BASE}/{ply_num}"
                        mqtt_client.publish(mqtt_topic, json.dumps(payload_teo), qos=1)
                        print(f"[MQTT -> {mqtt_topic}] Publicado {uci}")

                    self._send_json(200, {"ok": True, "mqtt_topic": mqtt_topic, **res})
                except Exception as e:
                    self._send_json(409, {"ok": False, "error": str(e), "attempted": uci})

            elif self.path == "/reiniciar":
                arbiter = ChessArbiter()
                self._send_json(200, {"ok": True, "fen": arbiter.board.fen()})
            else:
                self._send_json(404, {"error": "Ruta no encontrada"})


if __name__ == "__main__":
    try:
        mqtt_client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        mqtt_client.loop_start()
    except Exception as e:
        print(f"[MQTT] No se pudo iniciar cliente MQTT: {e}")

    server = ThreadingHTTPServer(("0.0.0.0", 8000), BoardAPIHandler)
    print("API Magic Chess activa en http://0.0.0.0:8000 (GET /estado | POST /jugada | MQTT TLS)")
    server.serve_forever()