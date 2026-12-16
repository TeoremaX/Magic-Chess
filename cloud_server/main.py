"""Servidor Central Magic Chess (API General + Lobby + Emparejamiento Automático)."""
from __future__ import annotations
import json
import logging
import os
import random
import ssl
import threading
import time
from pathlib import Path
from uuid import uuid4

import chess
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
import paho.mqtt.client as mqtt
from pydantic import BaseModel
import uvicorn

logging.basicConfig(level=logging.INFO, format="%(asctime)s [CLOUD] %(levelname)s: %(message)s")
LOG = logging.getLogger("magicchess-cloud")

MQTT_HOST = os.getenv("CLOUD_MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("CLOUD_MQTT_PORT", "8883"))
MQTT_USER = os.getenv("CLOUD_MQTT_USER", "magicchess")
MQTT_PASS = os.getenv("CLOUD_MQTT_PASS", "magic2026")
MQTT_TLS  = os.getenv("CLOUD_MQTT_TLS", "1").lower() in ("1", "true", "yes")
MQTT_CA   = os.getenv("CLOUD_MQTT_CA", "")
HTTP_HOST = os.getenv("CLOUD_HTTP_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("CLOUD_HTTP_PORT", "8000"))
STATE_FILE = Path(os.getenv("CLOUD_STATE_FILE", "cloud_server_state.json"))


class CloudHub:
    def __init__(self):
        self.lock = threading.RLock()
        self.boards: dict[str, dict] = {}
        self.queue: list[str] = []
        self.games: dict[str, dict] = {}
        self.mqtt_connected = False
        self._load()

        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="magicchess-cloud-hub")
        if MQTT_USER:
            self.mqtt.username_pw_set(MQTT_USER, MQTT_PASS)
        if MQTT_TLS:
            if MQTT_CA and os.path.exists(MQTT_CA):
                self.mqtt.tls_set(ca_certs=MQTT_CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
            else:
                self.mqtt.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLSv1_2)
                self.mqtt.tls_insecure_set(True)
        self.mqtt.on_connect = self._on_connect
        self.mqtt.on_disconnect = self._on_disconnect
        self.mqtt.on_message = self._on_message

    def _load(self):
        if not STATE_FILE.exists():
            return
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            for bid, info in data.get("boards", {}).items():
                self.boards[bid] = {
                    "board_id": bid,
                    "player_name": info.get("player_name", bid),
                    "status": "offline",
                    "game_id": None,
                    "last_seen": info.get("last_seen", 0),
                }
        except Exception as exc:
            LOG.warning("No se pudo cargar estado previo: %s", exc)

    def _save(self):
        try:
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"boards": self.boards}, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, STATE_FILE)
        except Exception as exc:
            LOG.warning("Error guardando estado: %s", exc)

    def start_mqtt(self):
        self.mqtt.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        self.mqtt.loop_start()

    def stop_mqtt(self):
        self.mqtt.loop_stop()
        self.mqtt.disconnect()

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        self.mqtt_connected = (rc == 0)
        if self.mqtt_connected:
            client.subscribe("magic/v2/lobby/presence/+", qos=1)
            client.subscribe("magic/v2/lobby/join", qos=1)
            client.subscribe("magic/v2/lobby/profile/+", qos=1)
            client.subscribe("magic/v2/games/+/moves/+/+", qos=1)
            LOG.info("Conectado a broker MQTT TLS (%s:%s)", MQTT_HOST, MQTT_PORT)
        else:
            LOG.error("Error conectando a MQTT: rc=%s", rc)

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.mqtt_connected = False
        LOG.warning("Desconectado del broker MQTT (%s)", rc)

    def register_board(self, board_id: str, player_name: str | None = None, status: str = "online") -> dict:
        with self.lock:
            existing = self.boards.get(board_id, {})
            clean_name = (player_name or "").strip() or existing.get("player_name") or board_id
            if status == "offline" and board_id in self.queue:
                self.queue.remove(board_id)
            record = {
                "board_id": board_id,
                "player_name": clean_name,
                "status": status,
                "game_id": existing.get("game_id") if status == "in_game" else None,
                "last_seen": int(time.time()),
            }
            self.boards[board_id] = record
            self._save()
            return dict(record)

    def enqueue_match(self, board_id: str, player_name: str | None = None, time_control_sec: int = 600) -> dict:
        with self.lock:
            rec = self.register_board(board_id, player_name=player_name, status="searching")
            if board_id not in self.queue:
                self.queue.append(board_id)
            LOG.info("Tablero %s (%s) buscando partida. Cola=%s", board_id, rec["player_name"], self.queue)

            if len(self.queue) >= 2:
                b1 = self.queue.pop(0)
                b2 = self.queue.pop(0)
                if b1 == b2:
                    self.queue.insert(0, b1)
                    return {"status": "searching", "queue_size": len(self.queue)}
                return self._create_match(b1, b2, time_control_sec)

            return {"status": "searching", "queue_size": len(self.queue)}

    def _create_match(self, board_a: str, board_b: str, time_control_sec: int = 600) -> dict:
        white_id, black_id = (board_a, board_b) if random.random() < 0.5 else (board_b, board_a)
        game_id = f"game-{uuid4().hex[:8]}"
        board = chess.Board()

        white_name = self.boards.get(white_id, {}).get("player_name", white_id)
        black_name = self.boards.get(black_id, {}).get("player_name", black_id)

        game = {
            "game_id": game_id,
            "white_board_id": white_id,
            "black_board_id": black_id,
            "white_name": white_name,
            "black_name": black_name,
            "fen": board.fen(),
            "moves": [],
            "turn": "white",
            "status": "active",
            "result": None,
            "time_control_sec": time_control_sec,
            "created_at": int(time.time()),
        }
        self.games[game_id] = game

        for bid in (white_id, black_id):
            if bid in self.boards:
                self.boards[bid]["status"] = "in_game"
                self.boards[bid]["game_id"] = game_id
        self._save()

        for bid, color, opp_id, opp_name in [
            (white_id, "white", black_id, black_name),
            (black_id, "black", white_id, white_name),
        ]:
            payload = {
                "event_type": "match_assigned",
                "game_id": game_id,
                "match_id": game_id,
                "your_color": color,
                "opponent_board_id": opp_id,
                "opponent_name": opp_name,
                "time_control_sec": time_control_sec,
            }
            self.mqtt.publish(f"magic/v2/board/{bid}/match_start", json.dumps(payload), qos=1)

        LOG.info("Partida creada %s: %s (%s) vs %s (%s)", game_id, white_name, white_id, black_name, black_id)
        return {"status": "matched", "game": game}

    def handle_move_event(self, game_id: str, sender_board_id: str, payload: dict):
        uci = (payload.get("uci") or "").strip().lower()
        if not uci:
            moves = (payload.get("atomic_actions") or {}).get("moves") or []
            if moves:
                uci = f"{moves[0]['from']}{moves[0]['to']}".lower()
                promo = (payload.get("game_context") or {}).get("promoted_to")
                if promo:
                    uci += str(promo).lower()
        if not uci:
            return

        with self.lock:
            game = self.games.get(game_id)
            if not game or game["status"] != "active":
                return
            if game["moves"] and game["moves"][-1] == uci:
                return

            board = chess.Board(game["fen"])
            expected_board = game["white_board_id"] if board.turn == chess.WHITE else game["black_board_id"]
            if sender_board_id != expected_board:
                LOG.warning("Jugada fuera de turno ignorada en %s por %s", game_id, sender_board_id)
                return

            try:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    LOG.warning("Jugada ilegal %s en %s", uci, game_id)
                    return
                board.push(move)
            except Exception as exc:
                LOG.warning("UCI inválido %s: %s", uci, exc)
                return

            game["moves"].append(uci)
            game["fen"] = board.fen()
            game["turn"] = "white" if board.turn == chess.WHITE else "black"
            if board.is_game_over(claim_draw=True):
                game["status"] = "finished"
                game["result"] = board.result(claim_draw=True)
                for bid in (game["white_board_id"], game["black_board_id"]):
                    if bid in self.boards:
                        self.boards[bid]["status"] = "online"
                        self.boards[bid]["game_id"] = None
                self._save()

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return

        topic = msg.topic
        parts = topic.split("/")
        if topic.startswith("magic/v2/lobby/presence/") and len(parts) == 5:
            bid = parts[4]
            self.register_board(bid, player_name=data.get("player_name"), status=data.get("status", "online"))
        elif topic.startswith("magic/v2/lobby/profile/") and len(parts) == 5:
            bid = parts[4]
            self.register_board(bid, player_name=data.get("player_name"), status=data.get("status", "online"))
        elif topic == "magic/v2/lobby/join":
            bid = data.get("board_id")
            if bid:
                self.enqueue_match(bid, player_name=data.get("player_name"), time_control_sec=int(data.get("time_control_sec", 600)))
        elif len(parts) == 6 and parts[2] == "games" and parts[4] == "moves":
            self.handle_move_event(parts[3], parts[5], data)


hub = CloudHub()
app = FastAPI(title="Magic Chess Cloud Server", version="2.0.0")


class ProfileUpdate(BaseModel):
    player_name: str


class JoinRequest(BaseModel):
    board_id: str
    player_name: str | None = None
    time_control_sec: int = 600


DASHBOARD_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Magic Chess Cloud</title>
<style>body{font:16px system-ui;max-width:860px;margin:32px auto;padding:16px;background:#0f172a;color:#e2e8f0}
.card{background:#1e293b;padding:16px;border-radius:10px;margin-bottom:16px;border:1px solid #334155}
button,input{font:inherit;padding:8px 12px;border-radius:6px;border:1px solid #475569;background:#334155;color:#fff;margin:4px}
button:hover{background:#475569;cursor:pointer}pre{background:#020617;padding:12px;border-radius:8px;overflow:auto}</style></head>
<body><h1>Magic Chess — Servidor Central</h1>
<div class="card"><h3>Conectar / Buscar partida desde web</h3>
<input id="bid" placeholder="board_id (ej. board_01)" value="board_01">
<input id="pname" placeholder="Tu nombre (ej. Joel)">
<button onclick="saveName()">Guardar nombre</button>
<button onclick="joinQueue()">Buscar partida online</button></div>
<div class="card"><h3>Tableros conectados y partidas activas</h3><button onclick="refresh()">Actualizar</button><pre id="out">Cargando...</pre></div>
<script>
async function refresh(){const r=await fetch('/api/lobby');document.getElementById('out').textContent=JSON.stringify(await r.json(),null,2)}
async function saveName(){const b=document.getElementById('bid').value.trim(),p=document.getElementById('pname').value.trim();
await fetch('/api/boards/'+encodeURIComponent(b)+'/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({player_name:p})});refresh()}
async function joinQueue(){const b=document.getElementById('bid').value.trim(),p=document.getElementById('pname').value.trim();
await fetch('/api/lobby/join',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({board_id:b,player_name:p})});refresh()}
refresh();setInterval(refresh,4000);
</script></body></html>"""


@app.on_event("startup")
def on_startup():
    hub.start_mqtt()


@app.on_event("shutdown")
def on_shutdown():
    hub.stop_mqtt()


@app.get("/", response_class=HTMLResponse)
def index():
    return DASHBOARD_HTML


@app.get("/api/health")
def health():
    with hub.lock:
        return {
            "status": "ok",
            "mqtt_connected": hub.mqtt_connected,
            "boards_count": len(hub.boards),
            "queue_size": len(hub.queue),
            "active_games": sum(1 for g in hub.games.values() if g["status"] == "active"),
        }


@app.get("/api/lobby")
def lobby():
    with hub.lock:
        return {
            "boards": list(hub.boards.values()),
            "queue": list(hub.queue),
            "games": list(hub.games.values())[-10:],
        }


@app.post("/api/boards/{board_id}/profile")
def update_profile(board_id: str, req: ProfileUpdate):
    rec = hub.register_board(board_id, player_name=req.player_name, status="online")
    hub.mqtt.publish(f"magic/v2/lobby/presence/{board_id}", json.dumps({"event_type": "presence", **rec}), qos=1, retain=True)
    return rec


@app.post("/api/lobby/join")
def join_lobby(req: JoinRequest):
    return hub.enqueue_match(req.board_id, player_name=req.player_name, time_control_sec=req.time_control_sec)


@app.get("/api/games/{game_id}")
def get_game(game_id: str):
    with hub.lock:
        game = hub.games.get(game_id)
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        return game


if __name__ == "__main__":
    uvicorn.run(app, host=HTTP_HOST, port=HTTP_PORT)