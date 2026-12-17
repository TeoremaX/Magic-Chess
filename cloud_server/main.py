"""Servidor Central Magic Chess (API General + Lobby + Espectador y Juego Web)."""
from __future__ import annotations

from contextlib import asynccontextmanager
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
MQTT_TLS = os.getenv("CLOUD_MQTT_TLS", "1").lower() in ("1", "true", "yes")
MQTT_CA = os.getenv("CLOUD_MQTT_CA", "")
HTTP_HOST = os.getenv("CLOUD_HTTP_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("CLOUD_HTTP_PORT", "8000"))
STATE_FILE = Path(os.getenv("CLOUD_STATE_FILE", "cloud_server_state.json"))
MAX_SAVED_GAMES = 40


def build_atomic_actions(board: chess.Board, move: chess.Move) -> dict:
    moves = [{"from": chess.square_name(move.from_square), "to": chess.square_name(move.to_square)}]
    removals: list[str] = []

    if board.is_capture(move):
        if board.is_en_passant(move):
            cap_sq = chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
        else:
            cap_sq = move.to_square
        removals.append(chess.square_name(cap_sq))

    if board.is_castling(move):
        rank = chess.square_rank(move.from_square)
        if chess.square_file(move.to_square) == 6:
            moves.append({"from": chess.square_name(chess.square(7, rank)), "to": chess.square_name(chess.square(5, rank))})
        else:
            moves.append({"from": chess.square_name(chess.square(0, rank)), "to": chess.square_name(chess.square(3, rank))})

    return {"moves": moves, "removals": removals}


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
            for gid, g in data.get("games", {}).items():
                status = g.get("status", "finished")
                result = g.get("result")
                reason = g.get("result_reason")
                if status == "active":
                    status = "finished"
                    result = result or "*"
                    reason = reason or "Reinicio del servidor"
                self.games[gid] = {
                    "game_id": gid,
                    "white_board_id": g.get("white_board_id", "?"),
                    "black_board_id": g.get("black_board_id", "?"),
                    "white_name": g.get("white_name", g.get("white_board_id", "?")),
                    "black_name": g.get("black_name", g.get("black_board_id", "?")),
                    "fen": g.get("fen", chess.STARTING_FEN),
                    "moves": list(g.get("moves", [])),
                    "san_moves": list(g.get("san_moves", [])),
                    "fens": list(g.get("fens", [g.get("fen", chess.STARTING_FEN)])),
                    "turn": g.get("turn", "white"),
                    "status": status,
                    "result": result,
                    "result_reason": reason,
                    "in_check": bool(g.get("in_check", False)),
                    "last_move": g.get("last_move"),
                    "last_move_at": g.get("last_move_at", g.get("created_at", 0)),
                    "time_control_sec": g.get("time_control_sec", 600),
                    "created_at": g.get("created_at", 0),
                }
        except Exception as exc:
            LOG.warning("No se pudo cargar estado previo: %s", exc)

    def _save(self):
        try:
            recent_games = dict(
                sorted(
                    self.games.items(),
                    key=lambda kv: kv[1].get("last_move_at", kv[1].get("created_at", 0)),
                    reverse=True,
                )[:MAX_SAVED_GAMES]
            )
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"boards": self.boards, "games": recent_games}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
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
            client.subscribe("magic/v2/games/+/moves/+", qos=1)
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
            existing = self.boards.get(board_id)
            if existing and existing.get("status") == "in_game" and existing.get("game_id"):
                active_g = self.games.get(existing["game_id"])
                if active_g and active_g.get("status") == "active":
                    return {"status": "in_game", "game": self._game_summary(active_g)}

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
        now = int(time.time())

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
            "san_moves": [],
            "fens": [board.fen()],
            "turn": "white",
            "status": "active",
            "result": None,
            "result_reason": None,
            "in_check": False,
            "last_move": None,
            "last_move_at": now,
            "time_control_sec": time_control_sec,
            "created_at": now,
        }
        self.games[game_id] = game

        for bid in (white_id, black_id):
            if bid in self.boards:
                self.boards[bid]["status"] = "in_game"
                self.boards[bid]["game_id"] = game_id
                self.boards[bid]["last_seen"] = now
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
        return {"status": "matched", "game": self._game_summary(game)}

    def _game_summary(self, g: dict) -> dict:
        return {
            "game_id": g["game_id"],
            "white_board_id": g["white_board_id"],
            "black_board_id": g["black_board_id"],
            "white_name": g["white_name"],
            "black_name": g["black_name"],
            "fen": g["fen"],
            "moves": g["moves"],
            "move_count": len(g["moves"]),
            "turn": g["turn"],
            "status": g["status"],
            "result": g["result"],
            "result_reason": g.get("result_reason"),
            "in_check": bool(g.get("in_check", False)),
            "last_move": g.get("last_move"),
            "last_move_at": g.get("last_move_at", g.get("created_at", 0)),
            "time_control_sec": g.get("time_control_sec", 600),
            "created_at": g.get("created_at", 0),
        }

    def _game_detail(self, g: dict) -> dict:
        legal: list[str] = []
        if g.get("status") == "active":
            try:
                legal = [m.uci() for m in chess.Board(g["fen"]).legal_moves]
            except Exception:
                legal = []
        return {
            **g,
            "move_count": len(g.get("moves", [])),
            "legal_moves": legal,
        }

    def _apply_move_locked(self, game: dict, sender_board_id: str, uci: str, board: chess.Board, move: chess.Move) -> dict:
        san = board.san(move)
        board.push(move)

        now = int(time.time())
        new_fen = board.fen()
        game["moves"].append(uci)
        game.setdefault("san_moves", []).append(san)
        game.setdefault("fens", [chess.STARTING_FEN]).append(new_fen)
        game["fen"] = new_fen
        game["turn"] = "white" if board.turn == chess.WHITE else "black"
        game["in_check"] = board.is_check()
        game["last_move"] = uci
        game["last_move_at"] = now

        if sender_board_id in self.boards:
            self.boards[sender_board_id]["last_seen"] = now

        fen_key = " ".join(new_fen.split(" ", 4)[:4])
        rep_count = sum(1 for f in game["fens"] if " ".join(f.split(" ", 4)[:4]) == fen_key)

        if board.is_checkmate():
            game["status"] = "finished"
            game["result"] = board.result()
            game["result_reason"] = "Jaque mate"
        elif board.is_stalemate():
            game["status"] = "finished"
            game["result"] = "1/2-1/2"
            game["result_reason"] = "Ahogado"
        elif board.is_insufficient_material():
            game["status"] = "finished"
            game["result"] = "1/2-1/2"
            game["result_reason"] = "Material insuficiente"
        elif rep_count >= 3:
            game["status"] = "finished"
            game["result"] = "1/2-1/2"
            game["result_reason"] = "Triple repetición"
        elif board.halfmove_clock >= 100:
            game["status"] = "finished"
            game["result"] = "1/2-1/2"
            game["result_reason"] = "Regla de 50 jugadas"

        if game["status"] == "finished":
            for bid in (game["white_board_id"], game["black_board_id"]):
                if bid in self.boards:
                    self.boards[bid]["status"] = "online"
                    self.boards[bid]["game_id"] = None
                    self.boards[bid]["last_seen"] = now

        self._save()
        LOG.info("[%s] %s juega %s (%s)", game["game_id"], sender_board_id, san, uci)
        return self._game_detail(game)

    def submit_move(self, game_id: str, board_id: str, uci: str) -> dict:
        clean_bid = (board_id or "").strip()
        clean_uci = (uci or "").strip().lower()
        if not clean_bid or not clean_uci:
            raise ValueError("Faltan board_id o uci")

        with self.lock:
            game = self.games.get(game_id)
            if not game:
                raise KeyError("Partida no encontrada")
            if game["status"] != "active":
                raise RuntimeError("La partida ya ha terminado")

            board = chess.Board(game["fen"])
            expected_board = game["white_board_id"] if board.turn == chess.WHITE else game["black_board_id"]
            if clean_bid != expected_board:
                raise PermissionError(f"No es el turno de {clean_bid} (turno de {expected_board})")

            try:
                move = chess.Move.from_uci(clean_uci)
            except ValueError as exc:
                raise ValueError(f"UCI inválido: {clean_uci}") from exc

            if move not in board.legal_moves:
                raise ValueError(f"Jugada ilegal: {clean_uci}")

            atomic = build_atomic_actions(board, move)
            detail = self._apply_move_locked(game, clean_bid, clean_uci, board, move)
            ply = len(game["moves"])

            payload: dict = {
                "event_type": "move",
                "game_id": game_id,
                "board_id": clean_bid,
                "uci": clean_uci,
                "atomic_actions": atomic,
            }
            if move.promotion:
                payload["game_context"] = {"promoted_to": clean_uci[4]}

        self.mqtt.publish(f"magic/v2/games/{game_id}/moves/{clean_bid}/{ply}", json.dumps(payload), qos=1)
        return detail

    def handle_move_event(self, game_id: str, sender_board_id: str, payload: dict):
        uci = (payload.get("uci") or "").strip().lower()
        promo = (payload.get("game_context") or {}).get("promoted_to")
        if not uci:
            moves = (payload.get("atomic_actions") or {}).get("moves") or []
            if moves:
                uci = f"{moves[0]['from']}{moves[0]['to']}".lower()
        if uci and len(uci) == 4 and promo:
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
                LOG.warning("Jugada fuera de turno ignorada en %s por %s (esperado %s)", game_id, sender_board_id, expected_board)
                return

            try:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    LOG.warning("Jugada ilegal %s en %s", uci, game_id)
                    return
                self._apply_move_locked(game, sender_board_id, uci, board, move)
            except Exception as exc:
                LOG.warning("UCI inválido %s: %s", uci, exc)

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
        elif len(parts) in (6, 7) and parts[0] == "magic" and parts[1] == "v2" and parts[2] == "games" and parts[4] == "moves":
            self.handle_move_event(parts[3], parts[5], data)


hub = CloudHub()


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.start_mqtt()
    try:
        yield
    finally:
        hub.stop_mqtt()


app = FastAPI(title="Magic Chess Cloud Server", version="2.2.0", lifespan=lifespan)


class ProfileUpdate(BaseModel):
    player_name: str


class JoinRequest(BaseModel):
    board_id: str
    player_name: str | None = None
    time_control_sec: int = 600


class MoveRequest(BaseModel):
    board_id: str
    uci: str


DASHBOARD_HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Magic Chess — Centro de Control y Espectador</title>
<style>
  :root {
    --bg: #0b1120;
    --panel: #131c2e;
    --panel-2: #182338;
    --border: #25334a;
    --border-hi: #385070;
    --text: #e6edf6;
    --muted: #8ea0b8;
    --emerald: #10b981;
    --emerald-bg: rgba(16, 185, 129, 0.14);
    --amber: #f59e0b;
    --amber-bg: rgba(245, 158, 11, 0.16);
    --sky: #38bdf8;
    --sky-bg: rgba(56, 189, 248, 0.14);
    --rose: #f43f5e;
    --rose-bg: rgba(244, 63, 94, 0.16);
    --sq-light: #e2e8f0;
    --sq-dark: #647c96;
    --sq-hl-light: #fde68a;
    --sq-hl-dark: #b49a4c;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: var(--sans);
    background: radial-gradient(circle at 18% 0%, #152238 0%, var(--bg) 52%);
    color: var(--text);
    min-height: 100vh;
  }
  .wrap { max-width: 1260px; margin: 0 auto; padding: 20px 20px 40px; }

  header {
    display: flex; align-items: center; justify-content: space-between;
    gap: 16px; flex-wrap: wrap;
    padding-bottom: 18px; margin-bottom: 20px;
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-icon {
    width: 40px; height: 40px; border-radius: 10px;
    background: linear-gradient(135deg, #1e293b, #0f172a);
    border: 1px solid var(--border-hi);
    display: grid; place-items: center; flex-shrink: 0;
  }
  .brand h1 { margin: 0; font-size: 1.25rem; letter-spacing: -0.02em; }
  .brand p { margin: 2px 0 0; font-size: 0.82rem; color: var(--muted); }
  .kpis { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  .pill {
    display: inline-flex; align-items: center; gap: 7px;
    padding: 6px 12px; border-radius: 999px;
    font-size: 0.8rem; font-weight: 600;
    background: var(--panel); border: 1px solid var(--border);
    font-variant-numeric: tabular-nums;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); display: inline-block; flex-shrink: 0; }
  .dot.ok { background: var(--emerald); box-shadow: 0 0 8px var(--emerald); }
  .dot.err { background: var(--rose); box-shadow: 0 0 8px var(--rose); }
  .dot.pulse { animation: pulse 1.6s infinite; }
  @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }

  .layout { display: grid; grid-template-columns: minmax(0, 1fr) 390px; gap: 20px; align-items: start; }
  @media (max-width: 980px) { .layout { grid-template-columns: 1fr; } }
  .stack { display: flex; flex-direction: column; gap: 16px; }
  .card {
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 14px; padding: 16px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.25);
  }
  .card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
  .card-title { margin: 0; font-size: 0.88rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }

  .stage { display: flex; flex-direction: column; gap: 12px; align-items: center; }
  .stage-bar {
    width: 100%; max-width: 580px;
    display: flex; align-items: center; justify-content: space-between;
    gap: 10px; padding: 10px 14px;
    background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px;
  }
  .player-info { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .color-swatch { width: 14px; height: 14px; border-radius: 4px; flex-shrink: 0; border: 1px solid #475569; }
  .color-swatch.w { background: #f8fafc; }
  .color-swatch.b { background: #0f172a; border-color: #94a3b8; }
  .player-name { font-weight: 700; font-size: 0.96rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .player-id { font-family: var(--mono); font-size: 0.75rem; color: var(--muted); }
  .turn-chip {
    font-size: 0.72rem; font-weight: 700; padding: 3px 9px; border-radius: 999px;
    background: var(--sky-bg); color: var(--sky); border: 1px solid rgba(56, 189, 248, 0.35);
    white-space: nowrap;
  }
  .turn-chip.mine { background: var(--emerald-bg); color: #6ee7b7; border-color: rgba(16, 185, 129, 0.45); }
  .turn-chip.check { background: var(--rose-bg); color: #fda4af; border-color: rgba(244, 63, 94, 0.45); }

  .play-hint {
    width: 100%; max-width: 580px;
    padding: 7px 12px; border-radius: 8px;
    font-size: 0.8rem; color: var(--muted);
    background: rgba(13, 21, 38, 0.7); border: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .play-hint.my-turn {
    color: #a7f3d0; background: var(--emerald-bg); border-color: rgba(16, 185, 129, 0.45);
    font-weight: 600;
  }

  .board-frame {
    position: relative; width: 100%; max-width: 580px; aspect-ratio: 1 / 1;
    border-radius: 10px; overflow: hidden;
    border: 2px solid var(--border-hi);
    box-shadow: 0 18px 40px rgba(0, 0, 0, 0.45);
    background: var(--sq-dark);
  }
  .board-grid {
    width: 100%; height: 100%;
    display: grid; grid-template-columns: repeat(8, 1fr); grid-template-rows: repeat(8, 1fr);
  }
  .sq { position: relative; display: flex; align-items: center; justify-content: center; user-select: none; }
  .sq.light { background: var(--sq-light); color: #334155; }
  .sq.dark { background: var(--sq-dark); color: #e2e8f0; }
  .sq.hl.light { background: var(--sq-hl-light); }
  .sq.hl.dark { background: var(--sq-hl-dark); }
  .sq.playable { cursor: pointer; }
  .sq.selected::before {
    content: ""; position: absolute; inset: 0; z-index: 0;
    background: rgba(16, 185, 129, 0.36);
    box-shadow: inset 0 0 0 3px #10b981;
  }
  .sq.target::after {
    content: ""; position: absolute; z-index: 2; pointer-events: none;
    width: 28%; height: 28%; border-radius: 50%;
    background: rgba(15, 23, 42, 0.42);
  }
  .sq.target.capture::after {
    width: 86%; height: 86%; background: transparent;
    border: 5px solid rgba(15, 23, 42, 0.42);
  }
  .sq.in-check::after {
    content: ""; position: absolute; inset: 0; z-index: 0; pointer-events: none;
    background: radial-gradient(circle, rgba(244, 63, 94, 0.85) 0%, rgba(244, 63, 94, 0.15) 68%, transparent 100%);
  }
  .sq svg {
    position: relative; z-index: 1;
    width: 84%; height: 84%;
    filter: drop-shadow(0 2px 2px rgba(0, 0, 0, 0.25));
    pointer-events: none;
  }
  .coord-r, .coord-f {
    position: absolute; z-index: 0;
    font-size: clamp(9px, 1.3vw, 11px); font-weight: 700; opacity: 0.72;
    pointer-events: none; line-height: 1;
  }
  .coord-r { top: 3px; left: 4px; }
  .coord-f { bottom: 3px; right: 4px; }

  .promo-overlay, .empty-banner {
    position: absolute; inset: 0; z-index: 5;
    background: rgba(11, 17, 32, 0.76); backdrop-filter: blur(2px);
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    text-align: center; padding: 24px; gap: 12px;
  }
  .promo-box {
    background: var(--panel); border: 1px solid var(--border-hi);
    border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 10px;
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.5);
  }
  .promo-choices { display: flex; gap: 8px; justify-content: center; }
  .promo-btn {
    width: 58px; height: 58px; padding: 6px;
    display: grid; place-items: center; border-radius: 10px;
    background: var(--sq-dark); border: 1px solid var(--border-hi);
  }
  .promo-btn:hover { background: #748fab; }
  .promo-btn svg { width: 100%; height: 100%; }
  .empty-banner h2 { margin: 0 0 6px; font-size: 1.15rem; }
  .empty-banner p { margin: 0; font-size: 0.88rem; color: var(--muted); max-width: 340px; }

  .controls {
    width: 100%; max-width: 580px;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
  }
  .btn-row { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  button {
    font: inherit; font-size: 0.82rem; font-weight: 600;
    padding: 7px 12px; border-radius: 8px;
    border: 1px solid var(--border-hi);
    background: var(--panel-2); color: var(--text);
    cursor: pointer; transition: background 0.12s, border-color 0.12s;
  }
  button:hover:not(:disabled) { background: #23334e; border-color: #4d6b91; }
  button:disabled { opacity: 0.4; cursor: default; }
  button.primary { background: #0284c7; border-color: #38bdf8; color: #fff; }
  button.primary:hover:not(:disabled) { background: #0369a1; }
  button.live-btn.active { background: var(--emerald-bg); border-color: var(--emerald); color: #6ee7b7; }
  .status-line {
    width: 100%; max-width: 580px;
    display: flex; align-items: center; justify-content: space-between;
    gap: 10px; font-size: 0.82rem; color: var(--muted); font-family: var(--mono);
  }

  .badge {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 2px 8px; border-radius: 999px;
    font-size: 0.72rem; font-weight: 700; white-space: nowrap;
  }
  .badge.live { background: var(--emerald-bg); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }
  .badge.fin { background: rgba(148, 163, 184, 0.14); color: #cbd5e1; border: 1px solid #334155; }
  .badge.search { background: var(--amber-bg); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.35); }
  .badge.online { background: var(--sky-bg); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.35); }
  .badge.off { background: rgba(100, 116, 139, 0.15); color: #94a3b8; border: 1px solid #334155; }

  .moves-box {
    max-height: 220px; overflow-y: auto;
    border: 1px solid var(--border); border-radius: 8px;
    background: #0d1526; font-family: var(--mono); font-size: 0.84rem;
    font-variant-numeric: tabular-nums;
  }
  .move-row { display: grid; grid-template-columns: 38px 1fr 1fr; border-bottom: 1px solid rgba(37, 51, 74, 0.5); }
  .move-row:last-child { border-bottom: none; }
  .move-num { padding: 5px 8px; color: var(--muted); text-align: right; background: rgba(255, 255, 255, 0.02); }
  .move-cell { padding: 5px 10px; cursor: pointer; border-radius: 4px; margin: 1px; }
  .move-cell:hover { background: #1e2d47; }
  .move-cell.active { background: #0369a1; color: #fff; font-weight: 700; }
  .empty-note { padding: 14px; text-align: center; color: var(--muted); font-size: 0.82rem; }

  .list { display: flex; flex-direction: column; gap: 8px; }
  .match-item {
    display: flex; flex-direction: column; gap: 5px;
    padding: 10px 12px; border-radius: 10px;
    background: var(--panel-2); border: 1px solid var(--border);
    cursor: pointer; transition: border-color 0.12s, background 0.12s;
  }
  .match-item:hover { border-color: var(--border-hi); background: #1d2a42; }
  .match-item.selected { border-color: var(--sky); background: rgba(56, 189, 248, 0.08); }
  .match-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .match-names { font-weight: 700; font-size: 0.88rem; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .match-meta { display: flex; justify-content: space-between; font-size: 0.74rem; color: var(--muted); font-family: var(--mono); }

  .board-row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 8px 10px; border-radius: 8px;
    background: rgba(13, 21, 38, 0.7); border: 1px solid var(--border);
  }
  .board-row.dim { opacity: 0.62; }
  .board-row-left { min-width: 0; }
  .board-row-name { font-weight: 600; font-size: 0.86rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .board-row-sub { font-family: var(--mono); font-size: 0.72rem; color: var(--muted); }
  details summary { cursor: pointer; font-size: 0.78rem; color: var(--muted); margin-top: 8px; user-select: none; }
  details summary:hover { color: var(--text); }

  .form-grid { display: flex; flex-direction: column; gap: 8px; }
  input {
    font: inherit; font-size: 0.86rem; padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--border-hi); background: #0d1526; color: var(--text); width: 100%;
  }
  input:focus { outline: none; border-color: var(--sky); }
  .feedback { font-size: 0.78rem; color: var(--emerald); min-height: 16px; }
  .feedback.err { color: #fda4af; }
  .toast {
    position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
    background: #1e293b; border: 1px solid var(--border-hi); color: #fff;
    padding: 8px 16px; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
    opacity: 0; pointer-events: none; transition: opacity 0.2s; z-index: 50;
  }
  .toast.show { opacity: 1; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="brand-icon" aria-hidden="true">
        <svg viewBox="0 0 45 45" width="26" height="26">
          <path d="M11 38 L34 38 L34 34.5 L11 34.5 Z M14 34.5 L15 17 L30 17 L31 34.5 Z M11 14 L11 9 L15.5 9 L15.5 11.5 L20 11.5 L20 9 L25 9 L25 11.5 L29.5 11.5 L29.5 9 L34 9 L34 14 L30 17 L15 17 Z" fill="#38bdf8" stroke="#0b1120" stroke-width="1"/>
        </svg>
      </div>
      <div>
        <h1>Magic Chess — Servidor Central</h1>
        <p>Centro de control, espectador y juego web en directo</p>
      </div>
    </div>
    <div class="kpis">
      <span class="pill"><span id="mqtt-dot" class="dot"></span><span id="mqtt-text">MQTT...</span></span>
      <span class="pill">Tableros <strong id="kpi-boards">0</strong></span>
      <span class="pill">En cola <strong id="kpi-queue">0</strong></span>
      <span class="pill">En vivo <strong id="kpi-active">0</strong></span>
    </div>
  </header>

  <main class="layout">
    <section class="card">
      <div class="stage">
        <div class="status-line">
          <span id="game-badge"><span class="badge off">Sin partida</span></span>
          <span id="game-meta">—</span>
        </div>

        <div id="play-hint" class="play-hint">
          <span>Modo espectador</span>
        </div>

        <div class="stage-bar">
          <div class="player-info">
            <span id="top-swatch" class="color-swatch b"></span>
            <div style="min-width:0">
              <div id="top-name" class="player-name">Negras</div>
              <div id="top-id" class="player-id">—</div>
            </div>
          </div>
          <span id="top-turn" class="turn-chip" style="display:none">Turno</span>
        </div>

        <div class="board-frame">
          <div id="board" class="board-grid" role="img" aria-label="Tablero de ajedrez"></div>
          <div id="empty-banner" class="empty-banner">
            <h2>Esperando partidas</h2>
            <p>Cuando dos tableros o bots se emparejen en el servidor, la partida aparecerá aquí en directo para poder verla o jugarla.</p>
          </div>
          <div id="promo-overlay" class="promo-overlay" style="display:none">
            <div class="promo-box">
              <div style="font-weight:700;font-size:0.9rem">Elige pieza de coronación</div>
              <div id="promo-choices" class="promo-choices"></div>
              <button id="promo-cancel" style="font-size:0.78rem">Cancelar</button>
            </div>
          </div>
        </div>

        <div class="stage-bar">
          <div class="player-info">
            <span id="bot-swatch" class="color-swatch w"></span>
            <div style="min-width:0">
              <div id="bot-name" class="player-name">Blancas</div>
              <div id="bot-id" class="player-id">—</div>
            </div>
          </div>
          <span id="bot-turn" class="turn-chip" style="display:none">Turno</span>
        </div>

        <div class="controls">
          <div class="btn-row">
            <button id="btn-first" title="Inicio" aria-label="Inicio">|&lt;</button>
            <button id="btn-prev" title="Jugada anterior (flecha izquierda)" aria-label="Anterior">&lt;</button>
            <button id="btn-next" title="Jugada siguiente (flecha derecha)" aria-label="Siguiente">&gt;</button>
            <button id="btn-live" class="live-btn active" title="Ir al directo">En directo</button>
          </div>
          <div class="btn-row">
            <button id="btn-flip" title="Girar tablero (tecla F)">Girar</button>
            <button id="btn-copy-link" title="Copiar enlace directo">Copiar enlace</button>
            <button id="btn-copy-fen" title="Copiar FEN actual">FEN</button>
          </div>
        </div>
      </div>
    </section>

    <aside class="stack">
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Jugadas</h2>
          <span id="ply-indicator" class="player-id">0 / 0</span>
        </div>
        <div id="moves-box" class="moves-box">
          <div class="empty-note">Sin movimientos todavía.</div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Partidas</h2>
          <button id="btn-refresh" style="padding:4px 9px;font-size:0.74rem">Actualizar</button>
        </div>
        <div id="games-list" class="list">
          <div class="empty-note">No hay partidas registradas.</div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Tableros conectados</h2>
        </div>
        <div id="boards-active" class="list"></div>
        <details id="boards-stale-wrap" style="display:none">
          <summary id="boards-stale-summary">Tableros inactivos (0)</summary>
          <div id="boards-stale" class="list" style="margin-top:8px"></div>
        </details>
      </div>

      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Jugar / Conectar desde web</h2>
        </div>
        <div class="form-grid">
          <input id="bid" placeholder="board_id (ej. board_01)" value="board_01">
          <input id="pname" placeholder="Tu nombre (ej. Joel)">
          <div class="btn-row">
            <button id="btn-save-name" style="flex:1">Guardar nombre</button>
            <button id="btn-join" class="primary" style="flex:1">Buscar partida</button>
          </div>
          <div id="form-fb" class="feedback"></div>
        </div>
      </div>
    </aside>
  </main>
</div>
<div id="toast" class="toast"></div>

<script>
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const FILES = "abcdefgh";
const STALE_SEC = 1800;

function pieceSvg(ch) {
  const isW = ch === ch.toUpperCase();
  const fill = isW ? "#f8fafc" : "#111827";
  const stroke = isW ? "#1e293b" : "#94a3b8";
  const sw = isW ? "1.6" : "1.15";
  const acc = isW ? "#1e293b" : "#cbd5e1";
  const t = ch.toLowerCase();
  let body = "";
  if (t === "p") {
    body = `<path d="M16.5 21C16.5 18.2 19 17 22.5 17C26 17 28.5 18.2 28.5 21L26 22.5L28 31.5C31.5 32.5 33 34.5 33 38L12 38C12 34.5 13.5 32.5 17 31.5L19 22.5Z"/>` +
           `<circle cx="22.5" cy="12.5" r="4.8"/>`;
  } else if (t === "r") {
    body = `<path d="M11 39L34 39L34 36L11 36Z"/>` +
           `<path d="M12.5 36L14 32L31 32L32.5 36Z"/>` +
           `<path d="M15 32L15 17L30 17L30 32Z"/>` +
           `<path d="M11 14L11 9L15.5 9L15.5 11.5L20 11.5L20 9L25 9L25 11.5L29.5 11.5L29.5 9L34 9L34 14L30 17L15 17Z"/>`;
  } else if (t === "b") {
    body = `<path d="M12 38.5L33 38.5L32 34.5L13 34.5Z"/>` +
           `<path d="M15 34.5C15 30 17.5 29.5 18 28L27 28C27.5 29.5 30 30 30 34.5Z"/>` +
           `<path d="M22.5 11C17.5 14 14.5 19.5 15.5 24C16.2 26.8 18 28 22.5 28C27 28 28.8 26.8 29.5 24C30.5 19.5 27.5 14 22.5 11Z"/>` +
           `<circle cx="22.5" cy="8.5" r="2.2"/>` +
           `<path d="M20 19.5L25.5 14.5" fill="none" stroke="${acc}" stroke-width="1.8"/>`;
  } else if (t === "n") {
    body = `<path d="M10.5 38.5L34.5 38.5L33.5 34.5L11.5 34.5Z"/>` +
           `<path d="M13 34.5C13.5 29 18.5 27.5 19.5 23.8L13.5 26.8C10.5 27.3 9.2 24.5 10.6 21.8L13.2 17C15.2 13 17.8 11 20.5 10.5L23.5 6.8L25.2 11.2C31.5 14 34 22.5 32.5 34.5Z"/>` +
           `<circle cx="17.6" cy="16.8" r="1.35" fill="${acc}" stroke="none"/>` +
           `<circle cx="12.3" cy="24" r="0.9" fill="${acc}" stroke="none"/>` +
           `<path d="M25.5 13C29.5 17 30.5 24 29.8 32" fill="none" stroke="${acc}" stroke-width="1.2"/>`;
  } else if (t === "q") {
    body = `<path d="M10.5 38.5L34.5 38.5L33 33.5L12 33.5Z"/>` +
           `<path d="M12.5 33.5L8.5 16L15.5 24L15 11.5L20 22.5L22.5 9.5L25 22.5L30 11.5L29.5 24L36.5 16L32.5 33.5Z"/>` +
           `<circle cx="8" cy="14" r="2"/><circle cx="14.8" cy="10" r="2"/><circle cx="22.5" cy="7.5" r="2.2"/>` +
           `<circle cx="30.2" cy="10" r="2"/><circle cx="37" cy="14" r="2"/>` +
           `<path d="M13 30.5H32" fill="none" stroke="${acc}" stroke-width="1.4"/>`;
  } else if (t === "k") {
    body = `<path d="M20.9 4.5H24.1V6.9H26.8V10.1H24.1V13.5H20.9V10.1H18.2V6.9H20.9Z"/>` +
           `<path d="M11 38.5L34 38.5L32.5 33.5L12.5 33.5Z"/>` +
           `<path d="M13 33.5C12.5 29 7.5 25.5 8.5 20C9.5 15 16.5 13 20.5 18.5L22.5 14L24.5 18.5C28.5 13 35.5 15 36.5 20C37.5 25.5 32.5 29 32 33.5Z"/>` +
           `<path d="M13.5 30.5H31.5" fill="none" stroke="${acc}" stroke-width="1.4"/>` +
           `<path d="M22.5 18.5V29.5" fill="none" stroke="${acc}" stroke-width="1.3"/>`;
  }
  return `<svg viewBox="0 0 45 45" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round" stroke-linecap="round">${body}</svg>`;
}

const SVG_CACHE = {};
"PNBRQKpnbrqk".split("").forEach(c => { SVG_CACHE[c] = pieceSvg(c); });

function loadPref(key, fallback) {
  try { return localStorage.getItem(key) || fallback; } catch (_) { return fallback; }
}
function savePref(key, val) {
  try { localStorage.setItem(key, val); } catch (_) {}
}

const S = {
  selectedGameId: new URLSearchParams(location.search).get("game") || null,
  currentGame: null,
  games: [],
  boards: [],
  serverTime: Math.floor(Date.now() / 1000),
  flipped: false,
  autoFlippedGameId: null,
  viewPly: 0,
  liveMode: true,
  myBoardId: loadPref("mc_board_id", "board_01"),
  selectedSq: null,
  pendingPromo: null,
  sendingMove: false,
  lastBoardKey: "",
  lastMovesKey: "",
};

const $ = id => document.getElementById(id);
$("bid").value = S.myBoardId;
$("pname").value = loadPref("mc_player_name", "");

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}
function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2200);
}
function relTime(ts) {
  if (!ts) return "nunca";
  const d = Math.max(0, S.serverTime - ts);
  if (d < 60) return `hace ${d} s`;
  if (d < 3600) return `hace ${Math.floor(d / 60)} min`;
  if (d < 86400) return `hace ${Math.floor(d / 3600)} h`;
  return `hace ${Math.floor(d / 86400)} d`;
}
function parseFen(fen) {
  const rows = [];
  const placement = (fen || START_FEN).split(" ")[0];
  for (const rank of placement.split("/")) {
    const row = [];
    for (const ch of rank) {
      if (/[1-8]/.test(ch)) {
        for (let k = 0; k < Number(ch); k++) row.push("");
      } else {
        row.push(ch);
      }
    }
    rows.push(row);
  }
  return rows.length === 8 ? rows : parseFen(START_FEN);
}

function getViewedState() {
  const g = S.currentGame;
  if (!g) {
    return { fen: START_FEN, lastMove: "", inCheck: false, totalPlies: 0, ply: 0, turn: "white" };
  }
  const moves = Array.isArray(g.moves) ? g.moves : [];
  const fens = Array.isArray(g.fens) && g.fens.length === moves.length + 1 ? g.fens : null;
  const totalPlies = moves.length;
  const ply = fens ? Math.max(0, Math.min(S.viewPly, totalPlies)) : totalPlies;
  const fen = fens ? fens[ply] : (g.fen || START_FEN);
  const turn = fen.split(" ")[1] === "b" ? "black" : "white";
  const lastMove = ply > 0 ? moves[ply - 1] : "";
  let inCheck = false;
  if (ply === totalPlies) {
    inCheck = Boolean(g.in_check);
  } else if (ply > 0 && Array.isArray(g.san_moves) && g.san_moves[ply - 1]) {
    const sm = g.san_moves[ply - 1];
    inCheck = sm.endsWith("+") || sm.endsWith("#");
  }
  return { fen, lastMove, inCheck, totalPlies, ply, turn };
}

function myRoleInGame(g) {
  if (!g || !S.myBoardId) return null;
  if (g.white_board_id === S.myBoardId) return "white";
  if (g.black_board_id === S.myBoardId) return "black";
  return null;
}

function canMoveNow() {
  const g = S.currentGame;
  if (!g || g.status !== "active" || S.sendingMove) return false;
  const st = getViewedState();
  if (st.ply !== st.totalPlies) return false;
  const role = myRoleInGame(g);
  return Boolean(role && role === st.turn);
}

function legalTargetsFor(sq) {
  const g = S.currentGame;
  if (!g || !sq || !Array.isArray(g.legal_moves)) return new Set();
  const out = new Set();
  for (const uci of g.legal_moves) {
    if (uci.slice(0, 2) === sq) out.add(uci.slice(2, 4));
  }
  return out;
}

function renderPromo() {
  const overlay = $("promo-overlay");
  if (!S.pendingPromo) {
    overlay.style.display = "none";
    return;
  }
  const isW = S.pendingPromo.color === "white";
  const labels = { q: "Dama", r: "Torre", b: "Alfil", n: "Caballo" };
  $("promo-choices").innerHTML = ["q", "r", "b", "n"].map(p => {
    const uci = `${S.pendingPromo.from}${S.pendingPromo.to}${p}`;
    const ch = isW ? p.toUpperCase() : p;
    return `<button class="promo-btn" data-uci="${uci}" title="${labels[p]}" aria-label="${labels[p]}">${SVG_CACHE[ch]}</button>`;
  }).join("");
  overlay.style.display = "flex";
}

function renderBoard() {
  const g = S.currentGame;
  const st = getViewedState();
  const role = myRoleInGame(g);
  const playable = canMoveNow();
  if (!playable && (S.selectedSq || S.pendingPromo)) {
    S.selectedSq = null;
    S.pendingPromo = null;
    renderPromo();
  }

  const targets = playable && S.selectedSq ? legalTargetsFor(S.selectedSq) : new Set();
  const targetStr = [...targets].sort().join(",");
  const key = `${st.fen}|${st.lastMove}|${st.inCheck}|${S.flipped}|${st.turn}|${playable}|${S.selectedSq || ""}|${targetStr}`;

  if (key !== S.lastBoardKey) {
    S.lastBoardKey = key;
    const rows = parseFen(st.fen);
    const hlFrom = st.lastMove ? st.lastMove.slice(0, 2) : "";
    const hlTo = st.lastMove ? st.lastMove.slice(2, 4) : "";
    const checkKing = st.inCheck ? (st.turn === "white" ? "K" : "k") : "";

    let html = "";
    for (let vr = 0; vr < 8; vr++) {
      for (let vc = 0; vc < 8; vc++) {
        const r = S.flipped ? 7 - vr : vr;
        const c = S.flipped ? 7 - vc : vc;
        const sqName = FILES[c] + (8 - r);
        const piece = rows[r][c];
        const cls = ["sq", (r + c) % 2 === 0 ? "light" : "dark"];
        if (sqName === hlFrom || sqName === hlTo) cls.push("hl");
        if (checkKing && piece === checkKing) cls.push("in-check");
        if (S.selectedSq === sqName) cls.push("selected");
        const isTarget = targets.has(sqName);
        if (isTarget) {
          cls.push("target");
          if (piece || (st.fen.split(" ")[3] === sqName && S.selectedSq && (rows[8 - Number(S.selectedSq[1])][FILES.indexOf(S.selectedSq[0])] || "").toLowerCase() === "p")) {
            cls.push("capture");
          }
        }
        const isMinePiece = playable && piece && (st.turn === "white" ? piece === piece.toUpperCase() : piece === piece.toLowerCase());
        if (isMinePiece || isTarget) cls.push("playable");
        const rCoord = vc === 0 ? `<span class="coord-r">${8 - r}</span>` : "";
        const fCoord = vr === 7 ? `<span class="coord-f">${FILES[c]}</span>` : "";
        const svg = piece && SVG_CACHE[piece] ? SVG_CACHE[piece] : "";
        html += `<div class="${cls.join(" ")}" data-sq="${sqName}" data-piece="${piece}">${rCoord}${fCoord}${svg}</div>`;
      }
    }
    $("board").innerHTML = html;
  }

  $("empty-banner").style.display = g ? "none" : "flex";
  const hint = $("play-hint");

  if (!g) {
    $("game-badge").innerHTML = `<span class="badge off">Sin partida</span>`;
    $("game-meta").textContent = "—";
    $("top-name").textContent = "Negras"; $("top-id").textContent = "—";
    $("bot-name").textContent = "Blancas"; $("bot-id").textContent = "—";
    $("top-turn").style.display = "none"; $("bot-turn").style.display = "none";
    hint.className = "play-hint";
    hint.innerHTML = `<span>Tu board_id actual: <code>${esc(S.myBoardId || "—")}</code></span>`;
  } else {
    const isActive = g.status === "active";
    if (isActive) {
      $("game-badge").innerHTML = `<span class="badge live"><span class="dot ok pulse"></span>EN VIVO</span>`;
    } else {
      const resTxt = g.result ? ` ${esc(g.result)}` : "";
      const why = g.result_reason ? ` · ${esc(g.result_reason)}` : "";
      $("game-badge").innerHTML = `<span class="badge fin">FINALIZADA${resTxt}${why}</span>`;
    }
    $("game-meta").textContent = `${g.game_id} · ${st.totalPlies} jug.`;

    const topIsWhite = S.flipped;
    $("top-swatch").className = "color-swatch " + (topIsWhite ? "w" : "b");
    $("top-name").textContent = topIsWhite ? g.white_name : g.black_name;
    $("top-id").textContent = topIsWhite ? g.white_board_id : g.black_board_id;

    $("bot-swatch").className = "color-swatch " + (topIsWhite ? "b" : "w");
    $("bot-name").textContent = topIsWhite ? g.black_name : g.white_name;
    $("bot-id").textContent = topIsWhite ? g.black_board_id : g.white_board_id;

    const showTurn = isActive || st.ply < st.totalPlies;
    const topHasTurn = showTurn && (topIsWhite ? st.turn === "white" : st.turn === "black");
    const botHasTurn = showTurn && !topHasTurn;

    const topIsMine = role && (topIsWhite ? role === "white" : role === "black");
    const botIsMine = role && !topIsMine;

    $("top-turn").style.display = topHasTurn ? "inline-flex" : "none";
    $("bot-turn").style.display = botHasTurn ? "inline-flex" : "none";
    $("top-turn").textContent = st.inCheck ? "JAQUE" : (topIsMine ? "Tu turno" : "Turno");
    $("bot-turn").textContent = st.inCheck ? "JAQUE" : (botIsMine ? "Tu turno" : "Turno");
    $("top-turn").className = "turn-chip" + (st.inCheck ? " check" : (topIsMine ? " mine" : ""));
    $("bot-turn").className = "turn-chip" + (st.inCheck ? " check" : (botIsMine ? " mine" : ""));

    if (!isActive) {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Partida finalizada (${esc(g.result || "—")}).</span>`;
    } else if (st.ply < st.totalPlies) {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Viendo historial (${st.ply}/${st.totalPlies}). Pulsa <strong>En directo</strong> para volver.</span>`;
    } else if (role === st.turn) {
      hint.className = "play-hint my-turn";
      hint.innerHTML = `<span>Tu turno (${esc(S.myBoardId)}, ${role === "white" ? "blancas" : "negras"}): haz clic en una pieza para mover.</span>`;
    } else if (role) {
      const opp = role === "white" ? g.black_name : g.white_name;
      hint.className = "play-hint";
      hint.innerHTML = `<span>Esperando jugada de <strong>${esc(opp)}</strong>...</span>`;
    } else {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Modo espectador (tu board_id: <code>${esc(S.myBoardId || "—")}</code>).</span>`;
    }
  }

  $("ply-indicator").textContent = `${st.ply} / ${st.totalPlies}`;
  $("btn-first").disabled = !g || st.ply <= 0;
  $("btn-prev").disabled = !g || st.ply <= 0;
  $("btn-next").disabled = !g || st.ply >= st.totalPlies;
  $("btn-live").classList.toggle("active", S.liveMode && st.ply === st.totalPlies);
  $("btn-copy-link").disabled = !g;
  $("btn-copy-fen").disabled = !g;
}

function renderMoves() {
  const g = S.currentGame;
  const st = getViewedState();
  const moves = g && Array.isArray(g.moves) ? g.moves : [];
  const sans = g && Array.isArray(g.san_moves) ? g.san_moves : [];
  const key = `${g ? g.game_id : ""}|${moves.length}|${st.ply}`;
  if (key === S.lastMovesKey) return;
  S.lastMovesKey = key;

  const box = $("moves-box");
  if (!moves.length) {
    box.innerHTML = `<div class="empty-note">Sin movimientos todavía.</div>`;
    return;
  }
  let html = "";
  for (let i = 0; i < moves.length; i += 2) {
    const num = Math.floor(i / 2) + 1;
    const wLbl = sans[i] || moves[i];
    const bLbl = i + 1 < moves.length ? (sans[i + 1] || moves[i + 1]) : "";
    const wAct = st.ply === i + 1 ? " active" : "";
    const bAct = st.ply === i + 2 ? " active" : "";
    html += `<div class="move-row">
      <div class="move-num">${num}.</div>
      <div class="move-cell${wAct}" data-ply="${i + 1}">${esc(wLbl)}</div>
      <div class="move-cell${bAct}" ${bLbl ? `data-ply="${i + 2}"` : ""}>${esc(bLbl)}</div>
    </div>`;
  }
  box.innerHTML = html;
  const active = box.querySelector(".move-cell.active");
  if (active) active.scrollIntoView({ block: "nearest" });
}

function renderLobby() {
  const list = $("games-list");
  if (!S.games.length) {
    list.innerHTML = `<div class="empty-note">No hay partidas registradas.</div>`;
  } else {
    list.innerHTML = S.games.map(g => {
      const sel = g.game_id === S.selectedGameId ? " selected" : "";
      const badge = g.status === "active"
        ? `<span class="badge live"><span class="dot ok pulse"></span>En vivo</span>`
        : `<span class="badge fin">${esc(g.result || "Fin")}</span>`;
      return `<div class="match-item${sel}" data-game-id="${esc(g.game_id)}">
        <div class="match-top">
          <span class="match-names">${esc(g.white_name)} vs ${esc(g.black_name)}</span>
          ${badge}
        </div>
        <div class="match-meta">
          <span>${esc(g.game_id)}</span>
          <span>${g.move_count ?? (g.moves ? g.moves.length : 0)} jug. · ${relTime(g.last_move_at || g.created_at)}</span>
        </div>
      </div>`;
    }).join("");
  }

  const activeGameIds = new Set(S.games.filter(g => g.status === "active").map(g => g.game_id));
  const activeBoards = [];
  const staleBoards = [];
  for (const b of [...S.boards].sort((a, z) => (z.last_seen || 0) - (a.last_seen || 0))) {
    const inRealActive = b.status === "in_game" && b.game_id && activeGameIds.has(b.game_id);
    const recent = b.last_seen && (S.serverTime - b.last_seen <= STALE_SEC);
    if (b.status !== "offline" && (inRealActive || recent)) activeBoards.push(b);
    else staleBoards.push(b);
  }

  const myBoard = S.boards.find(b => b.board_id === S.myBoardId);
  if (myBoard && myBoard.status === "in_game" && myBoard.game_id && activeGameIds.has(myBoard.game_id)) {
    setFeedback(`Emparejado en ${myBoard.game_id}. Juega en el tablero.`);
  }

  const renderBoardRow = (b, dim) => {
    let badge;
    if (b.status === "in_game" && activeGameIds.has(b.game_id)) badge = `<span class="badge live">En partida</span>`;
    else if (b.status === "searching" && !dim) badge = `<span class="badge search">Buscando</span>`;
    else if (b.status === "online" && !dim) badge = `<span class="badge online">Online</span>`;
    else badge = `<span class="badge off">Inactivo</span>`;
    return `<div class="board-row${dim ? " dim" : ""}">
      <div class="board-row-left">
        <div class="board-row-name">${esc(b.player_name)}</div>
        <div class="board-row-sub">${esc(b.board_id)} · ${relTime(b.last_seen)}</div>
      </div>
      ${badge}
    </div>`;
  };

  $("boards-active").innerHTML = activeBoards.length
    ? activeBoards.map(b => renderBoardRow(b, false)).join("")
    : `<div class="empty-note">Ningún tablero activo ahora mismo.</div>`;

  if (staleBoards.length) {
    $("boards-stale-wrap").style.display = "block";
    $("boards-stale-summary").textContent = `Ver tableros inactivos (${staleBoards.length})`;
    $("boards-stale").innerHTML = staleBoards.map(b => renderBoardRow(b, true)).join("");
  } else {
    $("boards-stale-wrap").style.display = "none";
  }
}

async function fetchGameDetail(forceLive = false) {
  if (!S.selectedGameId) {
    S.currentGame = null;
    renderBoard();
    renderMoves();
    return;
  }
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(S.selectedGameId));
    if (!r.ok) {
      S.currentGame = null;
      renderBoard();
      renderMoves();
      return;
    }
    const g = await r.json();
    const prevLen = S.currentGame && S.currentGame.game_id === g.game_id && Array.isArray(S.currentGame.moves)
      ? S.currentGame.moves.length : 0;
    const newLen = Array.isArray(g.moves) ? g.moves.length : 0;
    S.currentGame = g;

    if (S.autoFlippedGameId !== g.game_id) {
      const role = myRoleInGame(g);
      if (role) {
        S.flipped = (role === "black");
        S.autoFlippedGameId = g.game_id;
      }
    }

    if (forceLive || S.liveMode || prevLen === 0) {
      S.viewPly = newLen;
      if (forceLive) S.liveMode = true;
    }
    renderBoard();
    renderMoves();
  } catch (_) {}
}

async function submitMove(uci) {
  const g = S.currentGame;
  if (!g || S.sendingMove) return;
  S.sendingMove = true;
  S.pendingPromo = null;
  renderPromo();
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(g.game_id) + "/move", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ board_id: S.myBoardId, uci }),
    });
    const d = await r.json();
    if (!r.ok) {
      toast(d.detail || "No se pudo realizar la jugada");
      return;
    }
    S.selectedSq = null;
    S.currentGame = d;
    S.viewPly = Array.isArray(d.moves) ? d.moves.length : 0;
    S.liveMode = true;
    renderBoard();
    renderMoves();
    setTimeout(refresh, 300);
  } catch (_) {
    toast("Error de red al enviar la jugada");
  } finally {
    S.sendingMove = false;
    renderBoard();
  }
}

async function refresh() {
  try {
    const [hr, lr] = await Promise.all([fetch("/api/health"), fetch("/api/lobby")]);
    if (hr.ok) {
      const h = await hr.json();
      $("mqtt-dot").className = "dot " + (h.mqtt_connected ? "ok" : "err");
      $("mqtt-text").textContent = h.mqtt_connected ? `MQTT TLS · ${h.mqtt_port || 8883}` : "MQTT desconectado";
      $("kpi-boards").textContent = h.boards_count ?? 0;
      $("kpi-queue").textContent = h.queue_size ?? 0;
      $("kpi-active").textContent = h.active_games ?? 0;
    }
    if (lr.ok) {
      const l = await lr.json();
      S.boards = Array.isArray(l.boards) ? l.boards : [];
      S.games = Array.isArray(l.games) ? l.games : [];
      S.serverTime = l.server_time || Math.floor(Date.now() / 1000);

      const exists = S.selectedGameId && S.games.some(g => g.game_id === S.selectedGameId);
      if (!S.selectedGameId || (!exists && !S.currentGame)) {
        const myActive = S.games.find(g => g.status === "active" && myRoleInGame(g));
        const firstActive = S.games.find(g => g.status === "active");
        const pick = myActive || firstActive || S.games[0] || null;
        if (pick) selectGame(pick.game_id, false);
      }
      renderLobby();
    }
  } catch (_) {
    $("mqtt-dot").className = "dot err";
    $("mqtt-text").textContent = "Sin conexión";
  }
  await fetchGameDetail(false);
}

function selectGame(gid, pushUrl = true) {
  S.selectedGameId = gid;
  S.selectedSq = null;
  S.pendingPromo = null;
  S.liveMode = true;
  renderPromo();
  if (pushUrl) {
    const url = new URL(location.href);
    url.searchParams.set("game", gid);
    history.replaceState(null, "", url);
  }
  renderLobby();
  fetchGameDetail(true);
}

function stepPly(deltaOrAbs, isAbs = false) {
  const st = getViewedState();
  if (!S.currentGame) return;
  const target = isAbs ? deltaOrAbs : st.ply + deltaOrAbs;
  S.viewPly = Math.max(0, Math.min(target, st.totalPlies));
  S.liveMode = (S.viewPly === st.totalPlies);
  S.selectedSq = null;
  S.pendingPromo = null;
  renderPromo();
  renderBoard();
  renderMoves();
}

$("board").addEventListener("click", e => {
  const sqEl = e.target.closest(".sq");
  if (!sqEl || !canMoveNow() || S.pendingPromo) return;
  const sq = sqEl.dataset.sq;
  const piece = sqEl.dataset.piece || "";
  const g = S.currentGame;
  const st = getViewedState();
  const legal = Array.isArray(g.legal_moves) ? g.legal_moves : [];
  const isMine = piece && (st.turn === "white" ? piece === piece.toUpperCase() : piece === piece.toLowerCase());

  if (S.selectedSq) {
    if (sq === S.selectedSq) {
      S.selectedSq = null;
      renderBoard();
      return;
    }
    const matches = legal.filter(m => m.slice(0, 2) === S.selectedSq && m.slice(2, 4) === sq);
    if (matches.length === 1) {
      submitMove(matches[0]);
      return;
    }
    if (matches.length > 1) {
      S.pendingPromo = { from: S.selectedSq, to: sq, color: st.turn, options: matches };
      renderPromo();
      return;
    }
    if (isMine) {
      S.selectedSq = sq;
      renderBoard();
      return;
    }
    S.selectedSq = null;
    renderBoard();
  } else if (isMine) {
    S.selectedSq = sq;
    renderBoard();
  }
});

$("promo-choices").addEventListener("click", e => {
  const btn = e.target.closest("[data-uci]");
  if (btn) submitMove(btn.dataset.uci);
});
$("promo-cancel").addEventListener("click", () => {
  S.pendingPromo = null;
  S.selectedSq = null;
  renderPromo();
  renderBoard();
});

$("bid").addEventListener("input", () => {
  S.myBoardId = $("bid").value.trim();
  savePref("mc_board_id", S.myBoardId);
  S.selectedSq = null;
  S.pendingPromo = null;
  renderPromo();
  renderBoard();
});
$("pname").addEventListener("input", () => {
  savePref("mc_player_name", $("pname").value.trim());
});

$("games-list").addEventListener("click", e => {
  const item = e.target.closest("[data-game-id]");
  if (item) selectGame(item.dataset.gameId, true);
});
$("moves-box").addEventListener("click", e => {
  const cell = e.target.closest("[data-ply]");
  if (cell && cell.dataset.ply) stepPly(Number(cell.dataset.ply), true);
});
$("btn-first").addEventListener("click", () => stepPly(0, true));
$("btn-prev").addEventListener("click", () => stepPly(-1));
$("btn-next").addEventListener("click", () => stepPly(1));
$("btn-live").addEventListener("click", () => {
  const st = getViewedState();
  stepPly(st.totalPlies, true);
});
$("btn-flip").addEventListener("click", () => { S.flipped = !S.flipped; renderBoard(); });
$("btn-refresh").addEventListener("click", refresh);
$("btn-copy-link").addEventListener("click", () => {
  if (!S.selectedGameId) return;
  const url = `${location.origin}/?game=${encodeURIComponent(S.selectedGameId)}`;
  navigator.clipboard?.writeText(url).then(() => toast("Enlace de partida copiado")).catch(() => toast(url));
});
$("btn-copy-fen").addEventListener("click", () => {
  const fen = getViewedState().fen;
  navigator.clipboard?.writeText(fen).then(() => toast("FEN copiado")).catch(() => toast("No se pudo copiar FEN"));
});

document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
  if (e.key === "ArrowLeft") stepPly(-1);
  else if (e.key === "ArrowRight") stepPly(1);
  else if (e.key.toLowerCase() === "f") { S.flipped = !S.flipped; renderBoard(); }
});

function setFeedback(msg, isErr = false) {
  const el = $("form-fb");
  el.textContent = msg;
  el.className = "feedback" + (isErr ? " err" : "");
}
$("btn-save-name").addEventListener("click", async () => {
  const b = $("bid").value.trim(), p = $("pname").value.trim();
  if (!b || !p) return setFeedback("Indica board_id y nombre.", true);
  try {
    const r = await fetch("/api/boards/" + encodeURIComponent(b) + "/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ player_name: p }),
    });
    if (!r.ok) throw new Error();
    setFeedback(`Guardado como "${p}".`);
    refresh();
  } catch (_) {
    setFeedback("Error guardando nombre.", true);
  }
});
$("btn-join").addEventListener("click", async () => {
  const b = $("bid").value.trim(), p = $("pname").value.trim();
  if (!b) return setFeedback("Indica un board_id.", true);
  S.myBoardId = b;
  savePref("mc_board_id", b);
  try {
    const r = await fetch("/api/lobby/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ board_id: b, player_name: p || null }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error();
    if ((d.status === "matched" || d.status === "in_game") && d.game?.game_id) {
      setFeedback(`Emparejado en ${d.game.game_id}. Juega en el tablero.`);
      selectGame(d.game.game_id, true);
    } else {
      setFeedback(`Buscando rival... (${d.queue_size || 1} en cola)`);
    }
    refresh();
  } catch (_) {
    setFeedback("Error al buscar partida.", true);
  }
});

renderBoard();
refresh();
setInterval(refresh, 1500);
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return DASHBOARD_HTML


@app.get("/api/health")
def health():
    with hub.lock:
        return {
            "status": "ok",
            "mqtt_connected": hub.mqtt_connected,
            "mqtt_port": MQTT_PORT,
            "boards_count": len(hub.boards),
            "queue_size": len(hub.queue),
            "active_games": sum(1 for g in hub.games.values() if g["status"] == "active"),
            "server_time": int(time.time()),
        }


@app.get("/api/lobby")
def lobby():
    with hub.lock:
        ordered = sorted(
            hub.games.values(),
            key=lambda g: (1 if g["status"] == "active" else 0, g.get("last_move_at", g.get("created_at", 0))),
            reverse=True,
        )[:20]
        return {
            "boards": list(hub.boards.values()),
            "queue": list(hub.queue),
            "games": [hub._game_summary(g) for g in ordered],
            "server_time": int(time.time()),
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
        return hub._game_detail(game)


@app.post("/api/games/{game_id}/move")
def post_move(game_id: str, req: MoveRequest):
    try:
        return hub.submit_move(game_id, req.board_id, req.uci)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


if __name__ == "__main__":
    uvicorn.run(app, host=HTTP_HOST, port=HTTP_PORT)
