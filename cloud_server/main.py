"""Servidor Central Magic Chess v2.4.0 (Bots en servidor + Auth/Elo + Web Visual + MQTT)."""
from __future__ import annotations

from contextlib import asynccontextmanager
import copy
import hashlib
import hmac
import json
import logging
import os
import random
import re
import secrets
import shutil
import ssl
import threading
import time
import unicodedata
from pathlib import Path
from uuid import uuid4

import chess
import chess.engine
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
import paho.mqtt.client as mqtt
from pydantic import BaseModel
import uvicorn

logging.basicConfig(level=logging.INFO, format="%(asctime)s [CLOUD] %(levelname)s: %(message)s")
LOG = logging.getLogger("magicchess-cloud")

MQTT_HOST = os.getenv("CLOUD_MQTT_HOST", "127.0.0.1")
MQTT_PORT = int(os.getenv("CLOUD_MQTT_PORT", "8883"))
MQTT_USER = os.getenv("CLOUD_MQTT_USER", "magicchess")
MQTT_PASS = os.getenv("CLOUD_MQTT_PASS", "")
MQTT_TLS = os.getenv("CLOUD_MQTT_TLS", "1").lower() in ("1", "true", "yes")
MQTT_CA = os.getenv("CLOUD_MQTT_CA", "")
MQTT_TLS_INSECURE = os.getenv("CLOUD_MQTT_TLS_INSECURE", "").strip().lower() in ("1", "true", "yes")
HTTP_HOST = os.getenv("CLOUD_HTTP_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("CLOUD_HTTP_PORT", "8000"))
STATE_FILE = Path(os.getenv("CLOUD_STATE_FILE", "cloud_server_state.json"))
MAX_SAVED_GAMES = 60
MAX_SAVED_SESSIONS = 200
SESSION_TTL_SEC = int(os.getenv("CLOUD_SESSION_TTL_SEC", str(7 * 86400)))
MAX_SESSIONS_PER_USER = int(os.getenv("CLOUD_MAX_SESSIONS_PER_USER", "5"))
DEFAULT_ELO = 1200
K_FACTOR = 32
BOT_MIN_DELAY_SEC = 0.45
TOURNAMENT_TIME_CONTROLS = {180, 300, 600, 1200}

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{2,24}$")
PROMO_MAP = {
    "q": "q", "queen": "q",
    "r": "r", "rook": "r",
    "b": "b", "bishop": "b",
    "n": "n", "knight": "n",
}

# ---------- Motor en Python puro (sin dependencias externas) ----------

INF = 100000
MATE_SCORE = 30000

PIECE_VALUES = {
    1: 100,    # PAWN
    2: 320,    # KNIGHT
    3: 330,    # BISHOP
    4: 500,    # ROOK
    5: 900,    # QUEEN
    6: 20000,  # KING
}

PSTS = {
    1: [
         0,  0,  0,  0,  0,  0,  0,  0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
         5,  5, 10, 27, 27, 10,  5,  5,
         0,  0,  0, 24, 24,  0,  0,  0,
         5, -5,-10,  0,  0,-10, -5,  5,
         5, 10, 10,-20,-20, 10, 10,  5,
         0,  0,  0,  0,  0,  0,  0,  0,
    ],
    2: [
        -50,-40,-30,-30,-30,-30,-40,-50,
        -40,-20,  0,  0,  0,  0,-20,-40,
        -30,  0, 10, 15, 15, 10,  0,-30,
        -30,  5, 15, 20, 20, 15,  5,-30,
        -30,  0, 15, 20, 20, 15,  0,-30,
        -30,  5, 10, 15, 15, 10,  5,-30,
        -40,-20,  0,  5,  5,  0,-20,-40,
        -50,-40,-30,-30,-30,-30,-40,-50,
    ],
    3: [
        -20,-10,-10,-10,-10,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5, 10, 10,  5,  0,-10,
        -10,  5,  5, 10, 10,  5,  5,-10,
        -10,  0, 10, 10, 10, 10,  0,-10,
        -10, 10, 10, 10, 10, 10, 10,-10,
        -10,  5,  0,  0,  0,  0,  5,-10,
        -20,-10,-10,-10,-10,-10,-10,-20,
    ],
    4: [
         0,  0,  0,  0,  0,  0,  0,  0,
         5, 10, 10, 10, 10, 10, 10,  5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
         0,  0,  0,  5,  5,  0,  0,  0,
    ],
    5: [
        -20,-10,-10, -5, -5,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5,  5,  5,  5,  0,-10,
         -5,  0,  5,  5,  5,  5,  0, -5,
          0,  0,  5,  5,  5,  5,  0, -5,
        -10,  5,  5,  5,  5,  5,  0,-10,
        -10,  0,  5,  0,  0,  0,  0,-10,
        -20,-10,-10, -5, -5,-10,-10,-20,
    ],
}

KING_MID_PST = [
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -20,-30,-30,-40,-40,-30,-30,-20,
    -10,-20,-20,-20,-20,-20,-20,-10,
     20, 20,  0,  0,  0,  0, 20, 20,
     20, 30, 10,  0,  0, 10, 30, 20,
]

KING_END_PST = [
    -50,-40,-30,-20,-20,-30,-40,-50,
    -30,-20,-10,  0,  0,-10,-20,-30,
    -30,-10, 20, 30, 30, 20,-10,-30,
    -30,-10, 30, 40, 40, 30,-10,-30,
    -30,-10, 30, 40, 40, 30,-10,-30,
    -30,-10, 20, 30, 30, 20,-10,-30,
    -30,-30,  0,  0,  0,  0,-30,-30,
    -50,-30,-30,-30,-30,-30,-30,-50,
]


def _evaluate_board(board: chess.Board) -> int:
    score = 0
    non_pawn = 0
    w_king_sq = 0
    b_king_sq = 0
    for sq, piece in board.piece_map().items():
        pt = piece.piece_type
        if pt == chess.KING:
            if piece.color == chess.WHITE:
                w_king_sq = chess.square_mirror(sq)
            else:
                b_king_sq = sq
            continue
        val = PIECE_VALUES[pt]
        if pt != chess.PAWN:
            non_pawn += val
        pst_sq = chess.square_mirror(sq) if piece.color == chess.WHITE else sq
        pos = PSTS[pt][pst_sq]
        if piece.color == chess.WHITE:
            score += val + pos
        else:
            score -= val + pos
    if non_pawn <= 2600:
        score += KING_END_PST[w_king_sq] - KING_END_PST[b_king_sq]
    else:
        score += KING_MID_PST[w_king_sq] - KING_MID_PST[b_king_sq]
    return score if board.turn == chess.WHITE else -score


def _move_order_key(board: chess.Board, mv: chess.Move) -> int:
    score = 0
    if board.is_capture(mv):
        victim = board.piece_at(mv.to_square)
        attacker = board.piece_at(mv.from_square)
        v_val = PIECE_VALUES[victim.piece_type] if victim else PIECE_VALUES[chess.PAWN]
        a_val = PIECE_VALUES[attacker.piece_type] if attacker else 100
        score += 10 * v_val - a_val
    if mv.promotion:
        score += PIECE_VALUES[mv.promotion]
    if board.is_castling(mv):
        score += 60
    return score


def _qsearch(board: chess.Board, q_depth: int, alpha: int, beta: int, ply: int) -> int:
    in_check = board.is_check()
    if in_check:
        moves = list(board.legal_moves)
        if not moves:
            return -MATE_SCORE + ply
        if q_depth <= 0:
            return _evaluate_board(board)
    else:
        stand_pat = _evaluate_board(board)
        if stand_pat >= beta:
            return beta
        if stand_pat > alpha:
            alpha = stand_pat
        if q_depth <= 0:
            return alpha
        moves = [m for m in board.legal_moves if board.is_capture(m) or m.promotion]

    moves.sort(key=lambda m: _move_order_key(board, m), reverse=True)
    for mv in moves:
        board.push(mv)
        score = -_qsearch(board, q_depth - 1, -beta, -alpha, ply + 1)
        board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


def _negamax(board: chess.Board, depth: int, q_depth: int, alpha: int, beta: int, ply: int) -> int:
    if board.is_insufficient_material() or board.halfmove_clock >= 100 or board.is_repetition(2):
        return 0
    if depth <= 0:
        return _qsearch(board, q_depth, alpha, beta, ply)

    moves = list(board.legal_moves)
    if not moves:
        return (-MATE_SCORE + ply) if board.is_check() else 0

    moves.sort(key=lambda m: _move_order_key(board, m), reverse=True)
    for mv in moves:
        board.push(mv)
        score = -_negamax(board, depth - 1, q_depth, -beta, -alpha, ply + 1)
        board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


def choose_python_move(board: chess.Board, depth: int, q_depth: int, noise: int = 0, max_sec: float = 6.0) -> chess.Move:
    moves = sorted(board.legal_moves, key=lambda m: _move_order_key(board, m), reverse=True)
    if not moves:
        raise ValueError("Sin jugadas legales")
    if depth <= 0:
        return random.choice(moves)

    t0 = time.perf_counter()
    overall_best = moves[0]
    use_ab = (noise == 0)

    for cur_depth in range(1, depth + 1):
        if cur_depth > 1 and (time.perf_counter() - t0) > max_sec:
            break
        if overall_best in moves:
            moves.remove(overall_best)
            moves.insert(0, overall_best)

        iter_best_move = overall_best
        iter_best_key = -INF
        alpha = -INF
        completed = True

        for idx, mv in enumerate(moves):
            if cur_depth > 1 and idx > 0 and (time.perf_counter() - t0) > max_sec:
                completed = False
                break
            board.push(mv)
            if board.is_checkmate():
                board.pop()
                return mv
            if (
                board.is_stalemate()
                or board.is_insufficient_material()
                or board.halfmove_clock >= 100
                or board.is_repetition(3)
            ):
                score = 0
            else:
                ab_beta = -max(-INF + 1, alpha - 5) if (use_ab and alpha > -INF) else INF
                score = -_negamax(board, cur_depth - 1, q_depth, -INF, ab_beta, 1)
            board.pop()

            if score >= MATE_SCORE - 500 or score <= -MATE_SCORE + 500:
                key = score
            else:
                jitter = random.randint(-noise, noise) if noise > 0 else random.uniform(-2, 2)
                key = score + jitter

            if key > iter_best_key:
                iter_best_key = key
                iter_best_move = mv
            if use_ab and score > alpha:
                alpha = score

        if completed or cur_depth == 1:
            overall_best = iter_best_move
    return overall_best


# ---------- Catálogo de bots del servidor ----------

BOT_PRESETS: list[dict] = [
    {
        "id": "random", "name": "Bot Caos", "elo": 400, "engine": "random",
        "desc": "Al azar", "fallback": "random",
    },
    {
        "id": "easy", "name": "Bot Fácil", "elo": 700, "engine": "python",
        "depth": 1, "q_depth": 2, "noise": 110, "desc": "Python d1", "fallback": "easy",
    },
    {
        "id": "medium", "name": "Bot Medio", "elo": 1000, "engine": "python",
        "depth": 2, "q_depth": 3, "noise": 0, "desc": "Python d2", "fallback": "medium",
    },
    {
        "id": "hard", "name": "Bot Difícil", "elo": 1300, "engine": "python",
        "depth": 3, "q_depth": 4, "noise": 0, "desc": "Python d3", "fallback": "hard",
    },
    {
        "id": "sf_1000", "name": "Stockfish ~1000", "elo": 1000, "engine": "stockfish",
        "skill": 0, "depth": 1, "think_time": 2.0, "desc": "SF Skill 0", "fallback": "medium",
    },
    {
        "id": "sf_1400", "name": "Stockfish 1400", "elo": 1400, "engine": "stockfish",
        "uci_elo": 1400, "think_time": 0.35, "desc": "SF Elo 1400", "fallback": "hard",
    },
    {
        "id": "sf_1600", "name": "Stockfish 1600", "elo": 1600, "engine": "stockfish",
        "uci_elo": 1600, "think_time": 0.35, "desc": "SF Elo 1600", "fallback": "hard",
    },
    {
        "id": "sf_1800", "name": "Stockfish 1800", "elo": 1800, "engine": "stockfish",
        "uci_elo": 1800, "think_time": 0.45, "desc": "SF Elo 1800", "fallback": "hard",
    },
    {
        "id": "sf_2200", "name": "Stockfish 2200", "elo": 2200, "engine": "stockfish",
        "uci_elo": 2200, "think_time": 0.50, "desc": "SF Elo 2200", "fallback": "hard",
    },
    {
        "id": "sf_max", "name": "Stockfish Máx", "elo": 3000, "engine": "stockfish",
        "full_strength": True, "think_time": 0.60, "desc": "Sin límite", "fallback": "hard",
    },
]
BOT_PRESETS_BY_ID: dict[str, dict] = {b["id"]: b for b in BOT_PRESETS}


def find_stockfish_path() -> str | None:
    candidates = [
        os.getenv("CLOUD_STOCKFISH_PATH", "").strip(),
        shutil.which("stockfish") or "",
        "/usr/games/stockfish",
        "/usr/bin/stockfish",
        "/usr/local/bin/stockfish",
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def get_bot_preset(bot_level: str | None) -> dict:
    key = (bot_level or "medium").strip().lower()
    if key in BOT_PRESETS_BY_ID:
        return BOT_PRESETS_BY_ID[key]
    aliases = {
        "1000": "sf_1000", "1400": "sf_1400", "1600": "sf_1600",
        "1800": "sf_1800", "2200": "sf_2200", "max": "sf_max",
        "stockfish": "sf_1600", "pro": "hard", "facil": "easy",
        "medio": "medium", "dificil": "hard",
    }
    if key in aliases:
        return BOT_PRESETS_BY_ID[aliases[key]]
    valid = ", ".join(BOT_PRESETS_BY_ID.keys())
    raise ValueError(f"Nivel de bot inválido '{bot_level}'. Opciones: {valid}")


# ---------- Utilidades Auth / Ajédrez ----------

def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), dk.hex()


def verify_password(password: str, salt_hex: str, expected_hash_hex: str) -> bool:
    _, actual = hash_password(password, salt_hex)
    return hmac.compare_digest(actual, expected_hash_hex)


def extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip() or None
    return None


def is_bot_identity(board_id: str, name: str | None = None) -> bool:
    bl = (board_id or "").strip().lower()
    nl = (name or "").strip().lower()
    return bool(
        re.match(r"^(srv_bot_|sf_|bot([_-]|\d|$))", bl)
        or re.match(r"^(bot([_-]|\s|\d|$)|stockfish)", nl)
    )


def infer_bot_elo(board_id: str, name: str | None = None) -> int:
    bl = (board_id or "").strip().lower()
    if bl.startswith("srv_bot_"):
        pid = bl[len("srv_bot_"):]
        if pid in BOT_PRESETS_BY_ID:
            return int(BOT_PRESETS_BY_ID[pid]["elo"])
    text = f"{name or ''} {board_id or ''}"
    m = re.search(r"(?:elo|stockfish|sf)[\s_-]*(\d{3,4})(?!\d)", text, re.IGNORECASE)
    if not m:
        m = re.search(r"(?<![a-z0-9])(\d{3,4})(?!\d)", text, re.IGNORECASE)
    if m:
        val = int(m.group(1))
        if 300 <= val <= 3500:
            return val
    low = text.lower()
    if "hard" in low or "pro" in low or "difícil" in low or "dificil" in low:
        return 1300
    if "medium" in low or "med" in low:
        return 1000
    if "easy" in low or "fácil" in low or "facil" in low:
        return 700
    return 800


def sanitize_slug(text: str, fallback: str) -> str:
    def _clean(raw: str) -> str:
        norm = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9_.-]+", "_", norm.lower()).strip("_")[:24]
    return _clean(text) or _clean(fallback) or "player"


def public_user(u: dict) -> dict:
    return {
        "user_key": u["user_key"],
        "username": u["username"],
        "display_name": u.get("display_name", u["username"]),
        "auth_type": u.get("auth_type", "device"),
        "elo": int(u.get("elo", DEFAULT_ELO)),
        "peak_elo": int(u.get("peak_elo", u.get("elo", DEFAULT_ELO))),
        "wins": int(u.get("wins", 0)),
        "losses": int(u.get("losses", 0)),
        "draws": int(u.get("draws", 0)),
        "games_played": int(u.get("games_played", 0)),
        "linked_boards": list(u.get("linked_boards", [])),
        "fixed_elo": bool(u.get("fixed_elo", False)),
    }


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


# ---------- Gestor de bots integrados en Azure ----------

class ServerBotManager:
    def __init__(self, hub: "CloudHub"):
        self.hub = hub
        self.sf_path = find_stockfish_path()
        self._sf_lock = threading.Lock()
        self._engine: chess.engine.SimpleEngine | None = None
        self._last_sf_cfg: dict | None = None
        self._busy_lock = threading.Lock()
        self._busy_games: set[str] = set()
        self._stopping = False
        if self.sf_path:
            LOG.info("Stockfish detectado en %s", self.sf_path)
        else:
            LOG.warning("Stockfish no detectado en el servidor; los niveles SF usarán fallback Python.")

    def catalog(self) -> dict:
        bots = []
        for b in BOT_PRESETS:
            uses_sf = (b["engine"] == "stockfish")
            effective = "stockfish" if (uses_sf and self.sf_path) else b["fallback"]
            bots.append({
                "id": b["id"],
                "name": b["name"],
                "elo": b["elo"],
                "engine": b["engine"],
                "effective_engine": effective,
                "desc": b["desc"] if (not uses_sf or self.sf_path) else f"Fallback {b['fallback']}",
            })
        return {
            "stockfish_available": bool(self.sf_path),
            "stockfish_path": self.sf_path,
            "bots": bots,
        }

    def _ensure_engine_locked(self) -> chess.engine.SimpleEngine | None:
        if not self.sf_path or self._stopping:
            return None
        if self._engine is not None:
            return self._engine
        try:
            eng = chess.engine.SimpleEngine.popen_uci(self.sf_path)
            cfg = {}
            if "Threads" in eng.options:
                cfg["Threads"] = 1
            if "Hash" in eng.options:
                cfg["Hash"] = 32
            if cfg:
                eng.configure(cfg)
            self._engine = eng
            LOG.info("Instancia de Stockfish iniciada correctamente.")
            return eng
        except Exception as exc:
            LOG.error("No se pudo iniciar Stockfish (%s): %s", self.sf_path, exc)
            self._engine = None
            return None

    def _quit_engine_locked(self):
        if self._engine is not None:
            try:
                self._engine.quit()
            except Exception:
                pass
            self._engine = None
            self._last_sf_cfg = None

    def _compute_stockfish_move(self, board: chess.Board, preset: dict) -> chess.Move | None:
        with self._sf_lock:
            for attempt in range(2):
                eng = self._ensure_engine_locked()
                if eng is None:
                    return None
                try:
                    opts = eng.options
                    cfg: dict = {}
                    if preset.get("full_strength"):
                        if "UCI_LimitStrength" in opts:
                            cfg["UCI_LimitStrength"] = False
                        if "Skill Level" in opts:
                            cfg["Skill Level"] = 20
                        limit = chess.engine.Limit(time=float(preset.get("think_time", 0.6)))
                    elif preset.get("skill") is not None:
                        if "UCI_LimitStrength" in opts:
                            cfg["UCI_LimitStrength"] = False
                        if "Skill Level" in opts:
                            cfg["Skill Level"] = max(0, min(20, int(preset["skill"])))
                        d = int(preset.get("depth", 1))
                        limit = chess.engine.Limit(depth=d, time=max(0.5, float(preset.get("think_time", 0.5))))
                    elif preset.get("uci_elo") is not None:
                        if "UCI_LimitStrength" in opts and "UCI_Elo" in opts:
                            eo = opts["UCI_Elo"]
                            lo = eo.min if eo.min is not None else 1320
                            hi = eo.max if eo.max is not None else 3190
                            target = max(lo, min(hi, int(preset["uci_elo"])))
                            cfg["UCI_LimitStrength"] = True
                            cfg["UCI_Elo"] = target
                        limit = chess.engine.Limit(time=float(preset.get("think_time", 0.35)))
                    else:
                        limit = chess.engine.Limit(time=float(preset.get("think_time", 0.35)))

                    if cfg and cfg != self._last_sf_cfg:
                        eng.configure(cfg)
                        self._last_sf_cfg = dict(cfg)
                    res = eng.play(board, limit)
                    return res.move
                except Exception as exc:
                    LOG.warning("Error Stockfish intento %d: %s", attempt + 1, exc)
                    self._quit_engine_locked()
            return None

    def _choose_move(self, board: chess.Board, preset: dict) -> chess.Move:
        eng_type = preset["engine"]
        if eng_type == "stockfish" and self.sf_path:
            mv = self._compute_stockfish_move(board, preset)
            if mv is not None and mv in board.legal_moves:
                return mv
            fallback_id = preset.get("fallback", "hard")
            preset = BOT_PRESETS_BY_ID.get(fallback_id, BOT_PRESETS_BY_ID["hard"])
            eng_type = preset["engine"]

        if eng_type == "random":
            return random.choice(list(board.legal_moves))
        return choose_python_move(
            board,
            depth=int(preset.get("depth", 2)),
            q_depth=int(preset.get("q_depth", 3)),
            noise=int(preset.get("noise", 0)),
        )

    def schedule_if_needed(self, game_id: str):
        if self._stopping:
            return
        with self.hub.lock:
            g = self.hub.games.get(game_id)
            if not g or g.get("status") != "active":
                return
            turn_bid = g["white_board_id"] if g["turn"] == "white" else g["black_board_id"]
            if not turn_bid.startswith("srv_bot_"):
                return
        with self._busy_lock:
            if game_id in self._busy_games:
                return
            self._busy_games.add(game_id)
        threading.Thread(target=self._worker, args=(game_id,), daemon=True).start()

    def _worker(self, game_id: str):
        try:
            while not self._stopping:
                with self.hub.lock:
                    g = self.hub.games.get(game_id)
                    if not g or g.get("status") != "active":
                        return
                    turn_bid = g["white_board_id"] if g["turn"] == "white" else g["black_board_id"]
                    if not turn_bid.startswith("srv_bot_"):
                        return
                    preset_id = g.get("bot_level") or turn_bid[len("srv_bot_"):]
                    fen = g["fen"]
                    ply_before = len(g.get("moves") or [])

                preset = BOT_PRESETS_BY_ID.get(preset_id, BOT_PRESETS_BY_ID["medium"])
                board = chess.Board(fen)
                if board.is_game_over():
                    return

                t0 = time.perf_counter()
                mv = self._choose_move(board, preset)
                elapsed = time.perf_counter() - t0
                if elapsed < BOT_MIN_DELAY_SEC:
                    time.sleep(BOT_MIN_DELAY_SEC - elapsed)

                if self._stopping:
                    return
                with self.hub.lock:
                    g_now = self.hub.games.get(game_id)
                    if not g_now or g_now.get("status") != "active" or len(g_now.get("moves") or []) != ply_before:
                        return

                try:
                    self.hub.submit_move(game_id, turn_bid, mv.uci(), internal_bot=True)
                except (RuntimeError, PermissionError, KeyError):
                    return
        except Exception as exc:
            LOG.exception("Error en bot worker para %s: %s", game_id, exc)
        finally:
            with self._busy_lock:
                self._busy_games.discard(game_id)

    def shutdown(self):
        self._stopping = True
        with self._sf_lock:
            self._quit_engine_locked()


# ---------- Hub Central ----------

class CloudHub:
    def __init__(self):
        self.lock = threading.RLock()
        self.boards: dict[str, dict] = {}
        self.queue: list[str] = []
        self.games: dict[str, dict] = {}
        self.tournaments: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.mqtt_connected = False
        self._load()
        self.bots = ServerBotManager(self)

        mqtt_cid = os.getenv("CLOUD_MQTT_CLIENT_ID", "").strip() or f"magicchess-cloud-hub-{uuid4().hex[:6]}"
        self.mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=mqtt_cid)
        if MQTT_USER:
            self.mqtt.username_pw_set(MQTT_USER, MQTT_PASS)
        if MQTT_TLS:
            if MQTT_CA and os.path.exists(MQTT_CA):
                self.mqtt.tls_set(ca_certs=MQTT_CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
                if MQTT_TLS_INSECURE:
                    self.mqtt.tls_insecure_set(True)
            else:
                LOG.warning("CLOUD_MQTT_CA vacio: TLS sin verificar certificado")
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
            for ukey, u in data.get("users", {}).items():
                self.users[ukey] = dict(u)
            now_load = int(time.time())
            for tok, val in data.get("sessions", {}).items():
                if isinstance(val, str):
                    if val in self.users:
                        self.sessions[tok] = {"user_key": val, "created_at": now_load, "expires_at": now_load + SESSION_TTL_SEC}
                elif isinstance(val, dict):
                    ukey = val.get("user_key")
                    exp = int(val.get("expires_at") or 0)
                    if ukey in self.users and exp > now_load:
                        self.sessions[tok] = {
                            "user_key": ukey,
                            "created_at": int(val.get("created_at") or now_load),
                            "expires_at": exp,
                        }
            for bid, info in data.get("boards", {}).items():
                if bid.startswith("srv_bot_"):
                    continue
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
                    "white_account_id": g.get("white_account_id"),
                    "black_account_id": g.get("black_account_id"),
                    "white_elo_before": g.get("white_elo_before"),
                    "black_elo_before": g.get("black_elo_before"),
                    "white_elo_delta": g.get("white_elo_delta"),
                    "black_elo_delta": g.get("black_elo_delta"),
                    "white_is_bot": bool(g.get("white_is_bot", False)),
                    "black_is_bot": bool(g.get("black_is_bot", False)),
                    "bot_level": g.get("bot_level"),
                    "rated": bool(g.get("rated", False)),
                    "elo_applied": bool(g.get("elo_applied", True)),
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
                    "draw_offer_by": g.get("draw_offer_by") if status == "active" else None,
                    "last_move_at": g.get("last_move_at", g.get("created_at", 0)),
                    "time_control_sec": g.get("time_control_sec", 600),
                    "white_time_left": float(g.get("white_time_left", g.get("time_control_sec", 600))),
                    "black_time_left": float(g.get("black_time_left", g.get("time_control_sec", 600))),
                    "clock_started_at": float(g.get("clock_started_at", g.get("last_move_at", g.get("created_at", now_load)))),
                    "tournament_id": g.get("tournament_id"),
                    "tournament_round": g.get("tournament_round"),
                    "created_at": g.get("created_at", 0),
                }
            for tid, tournament in data.get("tournaments", {}).items():
                if isinstance(tournament, dict):
                    self.tournaments[tid] = copy.deepcopy(tournament)
            for game in self.games.values():
                if game.get("status") == "finished" and game.get("tournament_id"):
                    self._on_game_finished_locked(game)
        except Exception as exc:
            LOG.warning("No se pudo cargar estado previo: %s", exc)

    def _save(self):
        try:
            tournament_game_ids = {
                match.get("game_id")
                for tournament in self.tournaments.values()
                for round_data in tournament.get("rounds", [])
                for match in round_data.get("matches", [])
                if match.get("game_id")
            }
            recent_games = dict(
                sorted(
                    self.games.items(),
                    key=lambda kv: kv[1].get("last_move_at", kv[1].get("created_at", 0)),
                    reverse=True,
                )[:MAX_SAVED_GAMES]
            )
            for game_id in tournament_game_ids:
                if game_id in self.games:
                    recent_games[game_id] = self.games[game_id]
            now_save = int(time.time())
            self.sessions = {
                k: v for k, v in self.sessions.items()
                if isinstance(v, dict) and int(v.get("expires_at") or 0) > now_save
            }
            if len(self.sessions) > MAX_SAVED_SESSIONS:
                items = sorted(
                    self.sessions.items(),
                    key=lambda kv: int(kv[1].get("expires_at") or 0),
                    reverse=True,
                )[:MAX_SAVED_SESSIONS]
                self.sessions = dict(items)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "boards": self.boards,
                        "games": recent_games,
                        "users": self.users,
                        "sessions": self.sessions,
                        "tournaments": self.tournaments,
                    },
                    separators=(",", ":"),
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            os.replace(tmp, STATE_FILE)
        except Exception as exc:
            LOG.warning("Error guardando estado: %s", exc)

    def start_mqtt(self):
        self.mqtt.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        self.mqtt.loop_start()

    def stop_mqtt(self):
        self.bots.shutdown()
        try:
            self.mqtt.disconnect()
        except Exception:
            pass
        self.mqtt.loop_stop()

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        self.mqtt_connected = (rc == 0)
        if self.mqtt_connected:
            client.subscribe("magic/v2/lobby/presence/+", qos=1)
            client.subscribe("magic/v2/lobby/join", qos=1)
            client.subscribe("magic/v2/lobby/bot", qos=1)
            client.subscribe("magic/v2/lobby/profile/+", qos=1)
            client.subscribe("magic/v2/games/+/moves/+/+", qos=1)
            client.subscribe("magic/v2/games/+/resign", qos=1)
            client.subscribe("magic/v2/games/+/draw/offer", qos=1)
            client.subscribe("magic/v2/games/+/draw/respond", qos=1)
            client.subscribe("magic/v2/games/+/moves/+", qos=1)
            LOG.info("Conectado a broker MQTT TLS (%s:%s)", MQTT_HOST, MQTT_PORT)
        else:
            LOG.error("Error conectando a MQTT: rc=%s", rc)

    def _on_disconnect(self, client, userdata, flags, rc, properties=None):
        self.mqtt_connected = False
        LOG.warning("Desconectado del broker MQTT (%s)", rc)

    # ---------- Auth & Accounts ----------

    def _find_linked_user_locked(self, board_id: str) -> dict | None:
        for u in self.users.values():
            if u.get("auth_type") == "web" and board_id in (u.get("linked_boards") or []):
                return u
        return None

    def _resolve_account_locked(self, board_id: str, player_name: str | None = None) -> dict:
        now = int(time.time())
        clean_name = (player_name or "").strip()[:32] or board_id

        bl = (board_id or "").strip().lower()
        if bl.startswith("web:"):
            ukey = bl
            u = self.users.get(ukey)
            if u:
                u["last_seen"] = now
                return u

        if bl.startswith("srv_bot_"):
            pid = bl[len("srv_bot_"):]
            preset = BOT_PRESETS_BY_ID.get(pid)
            bname = preset["name"] if preset else clean_name
            fixed = int(preset["elo"]) if preset else infer_bot_elo(board_id, clean_name)
            ukey = f"bot:srv_{pid}"
            u = self.users.get(ukey)
            if not u:
                u = {
                    "user_key": ukey,
                    "username": board_id,
                    "display_name": bname,
                    "auth_type": "bot",
                    "elo": fixed,
                    "peak_elo": fixed,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0,
                    "games_played": 0,
                    "linked_boards": [],
                    "fixed_elo": True,
                    "created_at": now,
                    "last_seen": now,
                }
                self.users[ukey] = u
            else:
                u["display_name"] = bname
                u["elo"] = fixed
                u["peak_elo"] = max(int(u.get("peak_elo", fixed)), fixed)
                u["fixed_elo"] = True
                u["last_seen"] = now
            return u

        if is_bot_identity(board_id, clean_name):
            ukey = f"bot:{board_id.lower()}"
            fixed = infer_bot_elo(board_id, clean_name)
            u = self.users.get(ukey)
            if not u:
                u = {
                    "user_key": ukey,
                    "username": board_id,
                    "display_name": clean_name,
                    "auth_type": "bot",
                    "elo": fixed,
                    "peak_elo": fixed,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0,
                    "games_played": 0,
                    "linked_boards": [],
                    "fixed_elo": True,
                    "created_at": now,
                    "last_seen": now,
                }
                self.users[ukey] = u
            else:
                u["display_name"] = clean_name
                u["elo"] = fixed
                u["peak_elo"] = max(int(u.get("peak_elo", fixed)), fixed)
                u["fixed_elo"] = True
                u["last_seen"] = now
            return u

        linked = self._find_linked_user_locked(board_id)
        if linked:
            linked["last_seen"] = now
            return linked

        slug = sanitize_slug(clean_name, board_id)
        ukey = f"dev:{slug}"
        u = self.users.get(ukey)
        if not u:
            u = {
                "user_key": ukey,
                "username": slug,
                "display_name": clean_name,
                "auth_type": "device",
                "elo": DEFAULT_ELO,
                "peak_elo": DEFAULT_ELO,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "games_played": 0,
                "linked_boards": [],
                "fixed_elo": False,
                "created_at": now,
                "last_seen": now,
            }
            self.users[ukey] = u
        else:
            u["display_name"] = clean_name
            u["last_seen"] = now
        return u

    def _get_user_by_token_locked(self, token: str | None) -> dict | None:
        if not token:
            return None
        entry = self.sessions.get(token)
        if not entry:
            return None
        if isinstance(entry, str):
            return self.users.get(entry)
        if int(entry.get("expires_at") or 0) <= int(time.time()):
            self.sessions.pop(token, None)
            return None
        return self.users.get(entry.get("user_key"))

    def _issue_session_locked(self, ukey: str, now: int) -> str:
        self.sessions = {
            k: v for k, v in self.sessions.items()
            if not isinstance(v, dict) or int(v.get("expires_at") or 0) > now
        }
        mine = sorted(
            [
                (k, int(v.get("created_at") or 0))
                for k, v in self.sessions.items()
                if isinstance(v, dict) and v.get("user_key") == ukey
            ],
            key=lambda kv: kv[1],
        )
        while len(mine) >= MAX_SESSIONS_PER_USER:
            old_tok, _ = mine.pop(0)
            self.sessions.pop(old_tok, None)
        tok = secrets.token_urlsafe(32)
        self.sessions[tok] = {
            "user_key": ukey,
            "created_at": now,
            "expires_at": now + SESSION_TTL_SEC,
        }
        return tok

    def get_user_by_token(self, token: str | None) -> dict | None:
        with self.lock:
            u = self._get_user_by_token_locked(token)
            return public_user(u) if u else None

    def register_web_user(self, username: str, password: str, display_name: str | None = None) -> tuple[str, dict]:
        uname = (username or "").strip()
        if not USERNAME_RE.fullmatch(uname):
            raise ValueError("Usuario inválido: usa 2-24 caracteres (letras, números, _, . o -)")
        if uname.lower().startswith(("bot", "sf_", "srv_bot_", "web:", "dev:")):
            raise ValueError("Ese prefijo está reservado")
        if len(password or "") < 8:
            raise ValueError("La contraseña debe tener al menos 8 caracteres")

        ukey = f"web:{uname.lower()}"
        dname = (display_name or "").strip()[:32] or uname
        now = int(time.time())

        with self.lock:
            if ukey in self.users:
                raise FileExistsError("Ese nombre de usuario ya está registrado")
            salt_hex, hash_hex = hash_password(password)
            u = {
                "user_key": ukey,
                "username": uname,
                "display_name": dname,
                "auth_type": "web",
                "password_salt": salt_hex,
                "password_hash": hash_hex,
                "elo": DEFAULT_ELO,
                "peak_elo": DEFAULT_ELO,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "games_played": 0,
                "linked_boards": [],
                "fixed_elo": False,
                "created_at": now,
                "last_seen": now,
            }
            self.users[ukey] = u
            token = self._issue_session_locked(ukey, now)
            self.boards[ukey] = {
                "board_id": ukey,
                "player_name": dname,
                "status": "online",
                "game_id": None,
                "last_seen": now,
            }
            self._save()
            return token, public_user(u)

    def login_web_user(self, username: str, password: str) -> tuple[str, dict]:
        ukey = f"web:{(username or '').strip().lower()}"
        now = int(time.time())
        with self.lock:
            u = self.users.get(ukey)
            if not u or u.get("auth_type") != "web":
                raise PermissionError("Usuario o contraseña incorrectos")
            if not verify_password(password or "", u.get("password_salt", ""), u.get("password_hash", "")):
                raise PermissionError("Usuario o contraseña incorrectos")
            u["last_seen"] = now
            token = self._issue_session_locked(ukey, now)
            rec = self.boards.get(ukey)
            if not rec:
                self.boards[ukey] = {
                    "board_id": ukey,
                    "player_name": u["display_name"],
                    "status": "online",
                    "game_id": None,
                    "last_seen": now,
                }
            else:
                rec["last_seen"] = now
                rec["player_name"] = u["display_name"]
                if rec.get("status") == "offline":
                    rec["status"] = "online"
            self._save()
            return token, public_user(u)

    def logout_token(self, token: str | None):
        if not token:
            return
        with self.lock:
            if token in self.sessions:
                del self.sessions[token]
                self._save()

    def link_board(self, token: str | None, board_id: str) -> dict:
        clean_bid = (board_id or "").strip()
        if not clean_bid or len(clean_bid) > 40 or "/" in clean_bid or " " in clean_bid:
            raise ValueError("board_id inválido")
        if clean_bid.lower().startswith(("web:", "dev:", "bot", "sf_", "srv_bot_")):
            raise ValueError("No puedes vincular un ID virtual o de bot")

        with self.lock:
            u = self._get_user_by_token_locked(token)
            if not u:
                raise PermissionError("Debes iniciar sesión")
            owner = self._find_linked_user_locked(clean_bid)
            if owner and owner["user_key"] != u["user_key"]:
                raise FileExistsError(f"{clean_bid} ya está vinculado a otra cuenta")
            linked = u.setdefault("linked_boards", [])
            if clean_bid not in linked:
                linked.append(clean_bid)
            existing = self.boards.get(clean_bid, {})
            self.boards[clean_bid] = {
                "board_id": clean_bid,
                "player_name": u["display_name"],
                "status": existing.get("status", "online"),
                "game_id": existing.get("game_id"),
                "last_seen": int(time.time()),
            }
            self._save()
            rec = dict(self.boards[clean_bid])
            pub = public_user(u)

        self.mqtt.publish(f"magic/v2/lobby/presence/{clean_bid}", json.dumps({"event_type": "presence", **rec}), qos=1, retain=True)
        return pub

    def unlink_board(self, token: str | None, board_id: str) -> dict:
        clean_bid = (board_id or "").strip()
        with self.lock:
            u = self._get_user_by_token_locked(token)
            if not u:
                raise PermissionError("Debes iniciar sesión")
            linked = u.setdefault("linked_boards", [])
            if clean_bid in linked:
                linked.remove(clean_bid)
                self._save()
            return public_user(u)

    def get_leaderboard(self) -> dict:
        with self.lock:
            humans = [public_user(u) for u in self.users.values() if u.get("auth_type") in ("web", "device")]
            bots = [public_user(u) for u in self.users.values() if u.get("auth_type") == "bot"]
            humans.sort(key=lambda u: (-u["elo"], -u["games_played"], u["display_name"].lower()))
            bots.sort(key=lambda u: (-u["elo"], u["display_name"].lower()))
            return {
                "players": humans,
                "bots": bots,
                "k_factor": K_FACTOR,
                "default_elo": DEFAULT_ELO,
                "server_time": int(time.time()),
            }

    # ---------- Boards, Lobby & Matches ----------

    def register_board(self, board_id: str, player_name: str | None = None, status: str = "online") -> dict:
        if board_id.startswith("srv_bot_"):
            return {}
        with self.lock:
            existing = self.boards.get(board_id, {})
            linked = self._find_linked_user_locked(board_id)
            if linked:
                clean_name = linked["display_name"]
            else:
                clean_name = (player_name or "").strip()[:32] or existing.get("player_name") or board_id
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
            self._resolve_account_locked(board_id, clean_name)
            self._save()
            return dict(record)

    def leave_queue(self, board_id: str) -> dict:
        with self.lock:
            removed = False
            if board_id in self.queue:
                self.queue.remove(board_id)
                removed = True
            if board_id in self.boards and self.boards[board_id].get("status") == "searching":
                self.boards[board_id]["status"] = "online"
                self.boards[board_id]["last_seen"] = int(time.time())
            self._save()
            return {"status": "left" if removed else "not_in_queue", "queue_size": len(self.queue)}

    def enqueue_match(self, board_id: str, player_name: str | None = None, time_control_sec: int = 600) -> dict:
        with self.lock:
            existing = self.boards.get(board_id)
            if existing and existing.get("status") == "in_game" and existing.get("game_id"):
                active_g = self.games.get(existing["game_id"])
                if active_g and active_g.get("status") == "active":
                    return {"status": "in_game", "game": self._game_summary(active_g)}

            linked_me = self._find_linked_user_locked(board_id)
            my_key = board_id.lower() if board_id.startswith("web:") else (linked_me["user_key"] if linked_me else None)
            if my_key:
                for qbid in self.queue:
                    if qbid == board_id:
                        continue
                    q_linked = self._find_linked_user_locked(qbid)
                    q_key = qbid.lower() if qbid.startswith("web:") else (q_linked["user_key"] if q_linked else None)
                    if q_key == my_key:
                        raise ValueError("Ya estás en la cola con esta misma cuenta desde otro tablero.")

            rec = self.register_board(board_id, player_name=player_name, status="searching")
            if board_id not in self.queue:
                self.queue.append(board_id)
            LOG.info("Tablero %s (%s) buscando partida PvP. Cola=%s", board_id, rec.get("player_name"), self.queue)

            if len(self.queue) >= 2:
                b1 = self.queue.pop(0)
                b2 = self.queue.pop(0)
                if b1 == b2:
                    self.queue.insert(0, b1)
                    return {"status": "searching", "queue_size": len(self.queue)}
                return self._create_match(b1, b2, time_control_sec)

            return {"status": "searching", "queue_size": len(self.queue)}

    def start_bot_match(
        self,
        board_id: str,
        bot_level: str = "medium",
        player_name: str | None = None,
        color: str = "random",
        time_control_sec: int = 600,
    ) -> dict:
        clean_bid = (board_id or "").strip()
        if not clean_bid:
            raise ValueError("Falta board_id")
        if clean_bid.startswith("srv_bot_"):
            raise ValueError("ID reservado para bots del servidor")

        preset = get_bot_preset(bot_level)
        bot_bid = f"srv_bot_{preset['id']}"
        pref_color = (color or "random").strip().lower()
        if pref_color not in ("white", "black", "random"):
            pref_color = "random"

        with self.lock:
            existing = self.boards.get(clean_bid)
            if existing and existing.get("status") == "in_game" and existing.get("game_id"):
                active_g = self.games.get(existing["game_id"])
                if active_g and active_g.get("status") == "active":
                    return {"status": "in_game", "game": self._game_summary(active_g)}

            active_bots = sum(
                1 for g in self.games.values()
                if g.get("status") == "active"
                and (
                    str(g.get("white_board_id") or "").startswith("srv_bot_")
                    or str(g.get("black_board_id") or "").startswith("srv_bot_")
                )
            )
            if active_bots >= int(os.getenv("CLOUD_MAX_BOT_GAMES", "8")):
                raise RuntimeError("Demasiadas partidas contra bot activas ahora mismo.")

            if clean_bid in self.queue:
                self.queue.remove(clean_bid)
            self.register_board(clean_bid, player_name=player_name, status="online")

            if pref_color == "white":
                white_id, black_id = clean_bid, bot_bid
            elif pref_color == "black":
                white_id, black_id = bot_bid, clean_bid
            else:
                white_id, black_id = (clean_bid, bot_bid) if random.random() < 0.5 else (bot_bid, clean_bid)

            result = self._create_match(
                white_id,
                black_id,
                time_control_sec=time_control_sec,
                fixed_colors=True,
                bot_level=preset["id"],
            )
            game_id = result["game"]["game_id"]

        self.bots.schedule_if_needed(game_id)
        return result

    def create_tournament(
        self,
        name: str,
        tournament_format: str,
        time_control_sec: int,
        created_by: str,
    ) -> dict:
        clean_name = (name or "").strip()[:64]
        clean_format = (tournament_format or "").strip().lower()
        if not clean_name:
            raise ValueError("El nombre del torneo es obligatorio")
        if clean_format not in {"knockout", "rounds"}:
            raise ValueError("El formato debe ser 'knockout' o 'rounds'")
        if time_control_sec not in TOURNAMENT_TIME_CONTROLS:
            raise ValueError("Control de tiempo no válido; usa 180, 300, 600 o 1200 segundos")

        with self.lock:
            tournament_id = f"tournament-{uuid4().hex[:8]}"
            tournament = {
                "tournament_id": tournament_id,
                "name": clean_name,
                "format": clean_format,
                "time_control_sec": time_control_sec,
                "status": "draft",
                "participants": [],
                "rounds": [],
                "created_by": created_by,
                "created_at": int(time.time()),
            }
            self.tournaments[tournament_id] = tournament
            self._save()
            return copy.deepcopy(tournament)

    def _tournament_owner_locked(self, tournament: dict, token: str | None) -> bool:
        user = self._get_user_by_token_locked(token)
        return bool(user and user["user_key"] == tournament.get("created_by"))

    def _participant_account_key_locked(self, participant_id: str) -> str:
        if participant_id.startswith("web:"):
            user = self.users.get(participant_id.lower())
            if not user or user.get("auth_type") != "web":
                raise ValueError("No existe esa cuenta web")
            return user["user_key"]
        if participant_id.startswith("srv_bot_"):
            preset_id = participant_id[len("srv_bot_"):]
            if preset_id not in BOT_PRESETS_BY_ID:
                raise ValueError("Bot del servidor no válido")
            return self._resolve_account_locked(participant_id, participant_id)["user_key"]
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", participant_id):
            raise ValueError("Identificador de participante no válido")
        linked = self._find_linked_user_locked(participant_id)
        if linked:
            return linked["user_key"]
        name = self.boards.get(participant_id, {}).get("player_name", participant_id)
        return self._resolve_account_locked(participant_id, name)["user_key"]

    def add_tournament_participant(
        self,
        tournament_id: str,
        participant_id: str | None,
        token: str | None,
    ) -> dict:
        with self.lock:
            tournament = self.tournaments.get(tournament_id)
            if not tournament:
                raise KeyError("Torneo no encontrado")
            user = self._get_user_by_token_locked(token)
            is_owner = self._tournament_owner_locked(tournament, token)
            if participant_id is None:
                if not user or user.get("auth_type") != "web":
                    raise PermissionError("Inicia sesión para apuntarte al torneo")
                clean_id = user["user_key"]
            else:
                clean_id = participant_id.strip()
                if clean_id.lower().startswith("web:"):
                    clean_id = clean_id.lower()
                if not is_owner:
                    linked = self._find_linked_user_locked(clean_id)
                    is_self = bool(
                        user
                        and (
                            clean_id == user["user_key"]
                            or (linked and linked["user_key"] == user["user_key"])
                        )
                    )
                    if not is_self:
                        raise PermissionError("Solo el creador puede añadir a otros participantes")

            if tournament["status"] != "draft":
                raise RuntimeError("No se pueden cambiar participantes después de iniciar el torneo")
            if clean_id.startswith("srv_bot_") and not is_owner:
                raise PermissionError("Solo el creador puede añadir bots")
            account_key = self._participant_account_key_locked(clean_id)
            if any(
                participant == clean_id
                or self._participant_account_key_locked(participant) == account_key
                for participant in tournament["participants"]
            ):
                raise ValueError("Ese jugador ya participa en el torneo")
            if tournament["format"] == "knockout" and len(tournament["participants"]) >= 16:
                raise ValueError("El cuadro admite como máximo 16 participantes")

            tournament["participants"].append(clean_id)
            self._save()
            return copy.deepcopy(tournament)

    def _round_robin_pairings(self, participants: list[str], round_number: int) -> list[tuple[str | None, str | None]]:
        players: list[str | None] = list(participants)
        if len(players) % 2:
            players.append(None)
        rotating = players[1:]
        shift = (round_number - 1) % len(rotating)
        if shift:
            rotating = rotating[-shift:] + rotating[:-shift]
        players = [players[0], *rotating]
        return [
            (players[index], players[-index - 1])
            for index in range(len(players) // 2)
        ]

    def _round_robin_round_count(self, participant_count: int) -> int:
        slots = participant_count + participant_count % 2
        return slots - 1

    def start_tournament_round(self, tournament_id: str, token: str | None) -> dict:
        schedule_bots: list[str] = []
        with self.lock:
            tournament = self.tournaments.get(tournament_id)
            if not tournament:
                raise KeyError("Torneo no encontrado")
            for game in self.games.values():
                if game.get("status") == "active":
                    self._expire_clock_locked(game)
            if not self._tournament_owner_locked(tournament, token):
                raise PermissionError("Solo el creador puede lanzar rondas")
            if tournament["status"] == "finished":
                raise RuntimeError("El torneo ya ha terminado")

            participants = list(tournament["participants"])
            tournament_format = tournament["format"]
            rounds = tournament["rounds"]
            if rounds and rounds[-1].get("status") != "finished":
                raise RuntimeError("La ronda actual aún tiene partidas activas")

            if tournament_format == "knockout":
                if not rounds:
                    if len(participants) not in (4, 8, 16):
                        raise ValueError("Un cuadro necesita exactamente 4, 8 o 16 participantes")
                else:
                    previous_matches = rounds[-1]["matches"]
                    winners = [match.get("winner_id") for match in previous_matches]
                    if not all(winners):
                        raise RuntimeError("La ronda tiene partidas sin ganador; no se puede avanzar el cuadro")
                    participants = winners
                    if len(participants) == 1:
                        tournament["winner_id"] = participants[0]
                        tournament["status"] = "finished"
                        self._save()
                        return copy.deepcopy(tournament)
                    if len(participants) % 2:
                        raise RuntimeError("El cuadro quedó en un estado no válido")
            else:
                if len(participants) < 2:
                    raise ValueError("Se necesitan al menos 2 participantes")
                round_number = len(rounds) + 1
                if round_number > self._round_robin_round_count(len(participants)):
                    self._finish_rounds_tournament_locked(tournament)
                    self._save()
                    return copy.deepcopy(tournament)

            active_participants = {
                participant
                for game in self.games.values()
                if game.get("status") == "active"
                for participant in (game.get("white_board_id"), game.get("black_board_id"))
            }
            if any(participant in active_participants for participant in participants):
                raise RuntimeError("Un participante ya tiene otra partida activa")

            round_number = len(rounds) + 1
            match_pairs = (
                list(zip(participants[::2], participants[1::2]))
                if tournament_format == "knockout"
                else self._round_robin_pairings(participants, round_number)
            )
            round_data = {
                "round_number": round_number,
                "status": "active",
                "matches": [],
            }
            for white_id, black_id in match_pairs:
                if white_id is None or black_id is None:
                    participant = white_id or black_id
                    round_data["matches"].append({
                        "game_id": None,
                        "white_id": participant,
                        "black_id": None,
                        "winner_id": participant,
                        "status": "bye",
                    })
                    continue
                result = self._create_match(
                    white_id,
                    black_id,
                    time_control_sec=tournament["time_control_sec"],
                    fixed_colors=True,
                    tournament_id=tournament_id,
                    tournament_round=round_number,
                )
                game_id = result["game"]["game_id"]
                round_data["matches"].append({
                    "game_id": game_id,
                    "white_id": white_id,
                    "black_id": black_id,
                    "winner_id": None,
                    "status": "active",
                })
                schedule_bots.append(game_id)

            round_data["status"] = (
                "finished"
                if all(match["status"] != "active" for match in round_data["matches"])
                else "active"
            )
            rounds.append(round_data)
            tournament["status"] = "active"
            self._save()
            response = copy.deepcopy(tournament)

        for game_id in schedule_bots:
            self.bots.schedule_if_needed(game_id)
        return response

    def _on_game_finished_locked(self, game: dict):
        tournament_id = game.get("tournament_id")
        tournament = self.tournaments.get(tournament_id)
        if not tournament:
            return
        winner_id = None
        if game.get("result") == "1-0":
            winner_id = game["white_board_id"]
        elif game.get("result") == "0-1":
            winner_id = game["black_board_id"]

        for round_data in tournament.get("rounds", []):
            for match in round_data.get("matches", []):
                if match.get("game_id") != game["game_id"]:
                    continue
                match["status"] = "finished"
                match["winner_id"] = winner_id
                match["result"] = game.get("result")
                match["result_reason"] = game.get("result_reason")
                round_data["status"] = (
                    "finished"
                    if all(item.get("status") in ("finished", "bye") for item in round_data["matches"])
                    else "active"
                )
                break

        if tournament["format"] == "knockout":
            latest_round = tournament.get("rounds", [])[-1] if tournament.get("rounds") else {}
            if (
                latest_round.get("status") == "finished"
                and len(latest_round.get("matches", [])) == 1
                and latest_round["matches"][0].get("winner_id")
            ):
                tournament["winner_id"] = latest_round["matches"][0]["winner_id"]
                tournament["status"] = "finished"
        elif (
            tournament.get("rounds")
            and len(tournament["rounds"]) >= self._round_robin_round_count(len(tournament["participants"]))
            and all(item.get("status") == "finished" for item in tournament["rounds"])
        ):
            self._finish_rounds_tournament_locked(tournament)

    def _finish_rounds_tournament_locked(self, tournament: dict):
        scores = {participant: 0.0 for participant in tournament["participants"]}
        for round_data in tournament.get("rounds", []):
            for match in round_data.get("matches", []):
                winner = match.get("winner_id")
                if match.get("status") == "bye" and winner in scores:
                    scores[winner] += 1.0
                    continue
                game = self.games.get(match.get("game_id"))
                if not game:
                    continue
                if game.get("result") == "1-0":
                    scores[game["white_board_id"]] += 1.0
                elif game.get("result") == "0-1":
                    scores[game["black_board_id"]] += 1.0
                elif game.get("result") == "1/2-1/2":
                    scores[game["white_board_id"]] += 0.5
                    scores[game["black_board_id"]] += 0.5
        top_score = max(scores.values(), default=0.0)
        leaders = [participant for participant, score in scores.items() if score == top_score]
        tournament["standings"] = [
            {"participant_id": participant, "points": score}
            for participant, score in sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        ]
        tournament["winner_id"] = leaders[0] if len(leaders) == 1 else None
        tournament["status"] = "finished"

    def _create_match(
        self,
        board_a: str,
        board_b: str,
        time_control_sec: int = 600,
        fixed_colors: bool = False,
        bot_level: str | None = None,
        tournament_id: str | None = None,
        tournament_round: int | None = None,
    ) -> dict:
        if fixed_colors:
            white_id, black_id = board_a, board_b
        else:
            white_id, black_id = (board_a, board_b) if random.random() < 0.5 else (board_b, board_a)

        game_id = f"game-{uuid4().hex[:8]}"
        board = chess.Board()
        now_float = time.time()
        now = int(now_float)

        white_name_raw = self.boards.get(white_id, {}).get("player_name", white_id)
        black_name_raw = self.boards.get(black_id, {}).get("player_name", black_id)
        w_acc = self._resolve_account_locked(white_id, white_name_raw)
        b_acc = self._resolve_account_locked(black_id, black_name_raw)

        white_name = w_acc["display_name"]
        black_name = b_acc["display_name"]
        w_bot = bool(w_acc.get("fixed_elo", False))
        b_bot = bool(b_acc.get("fixed_elo", False))
        rated = (w_acc["user_key"] != b_acc["user_key"]) and not (w_bot and b_bot)

        game = {
            "game_id": game_id,
            "white_board_id": white_id,
            "black_board_id": black_id,
            "white_name": white_name,
            "black_name": black_name,
            "white_account_id": w_acc["user_key"],
            "black_account_id": b_acc["user_key"],
            "white_elo_before": int(w_acc.get("elo", DEFAULT_ELO)),
            "black_elo_before": int(b_acc.get("elo", DEFAULT_ELO)),
            "white_elo_delta": None,
            "black_elo_delta": None,
            "white_is_bot": w_bot,
            "black_is_bot": b_bot,
            "bot_level": bot_level,
            "rated": rated,
            "elo_applied": False,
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
            "draw_offer_by": None,
            "last_move_at": now,
            "time_control_sec": time_control_sec,
            "white_time_left": float(time_control_sec),
            "black_time_left": float(time_control_sec),
            "clock_started_at": now_float,
            "tournament_id": tournament_id,
            "tournament_round": tournament_round,
            "created_at": now,
        }
        self.games[game_id] = game

        for bid in (white_id, black_id):
            if not bid.startswith("srv_bot_") and bid in self.boards:
                self.boards[bid]["status"] = "in_game"
                self.boards[bid]["game_id"] = game_id
                self.boards[bid]["last_seen"] = now
        self._save()

        for bid, color, opp_id, opp_name in [
            (white_id, "white", black_id, black_name),
            (black_id, "black", white_id, white_name),
        ]:
            if bid.startswith("srv_bot_"):
                continue
            payload = {
                "event_type": "match_assigned",
                "game_id": game_id,
                "match_id": game_id,
                "your_color": color,
                "opponent_board_id": opp_id,
                "opponent_name": opp_name,
                "bot_level": bot_level,
                "time_control_sec": time_control_sec,
            }
            self.mqtt.publish(f"magic/v2/board/{bid}/match_start", json.dumps(payload), qos=1)

        LOG.info("Partida creada %s: %s (%s) vs %s (%s)", game_id, white_name, white_id, black_name, black_id)
        return {"status": "matched", "game": self._game_summary(game)}

    def _apply_elo_locked(self, game: dict):
        if game.get("elo_applied"):
            return
        game["elo_applied"] = True
        if not game.get("rated"):
            return
        result = game.get("result")
        if result not in ("1-0", "0-1", "1/2-1/2"):
            return
        if len(game.get("moves") or []) < 2:
            return

        w_acc = self.users.get(game.get("white_account_id") or "")
        b_acc = self.users.get(game.get("black_account_id") or "")
        if not w_acc or not b_acc or w_acc["user_key"] == b_acc["user_key"]:
            return

        r_w = int(w_acc.get("elo", DEFAULT_ELO))
        r_b = int(b_acc.get("elo", DEFAULT_ELO))
        game["white_elo_before"] = r_w
        game["black_elo_before"] = r_b

        s_w = 1.0 if result == "1-0" else (0.0 if result == "0-1" else 0.5)
        s_b = 1.0 - s_w
        e_w = 1.0 / (1.0 + 10.0 ** ((r_b - r_w) / 400.0))
        e_b = 1.0 - e_w

        d_w = 0 if w_acc.get("fixed_elo") else int(round(K_FACTOR * (s_w - e_w)))
        d_b = 0 if b_acc.get("fixed_elo") else int(round(K_FACTOR * (s_b - e_b)))
        game["white_elo_delta"] = d_w
        game["black_elo_delta"] = d_b

        for acc, delta, score in ((w_acc, d_w, s_w), (b_acc, d_b, s_b)):
            acc["games_played"] = int(acc.get("games_played", 0)) + 1
            if score == 1.0:
                acc["wins"] = int(acc.get("wins", 0)) + 1
            elif score == 0.0:
                acc["losses"] = int(acc.get("losses", 0)) + 1
            else:
                acc["draws"] = int(acc.get("draws", 0)) + 1
            if not acc.get("fixed_elo"):
                new_elo = max(100, int(acc.get("elo", DEFAULT_ELO)) + delta)
                acc["elo"] = new_elo
                acc["peak_elo"] = max(int(acc.get("peak_elo", new_elo)), new_elo)

        LOG.info(
            "Elo actualizado en %s: %s %d (%+d) vs %s %d (%+d)",
            game["game_id"], w_acc["display_name"], r_w, d_w, b_acc["display_name"], r_b, d_b,
        )

    def _release_boards_locked(self, game: dict, now: int):
        for bid in (game["white_board_id"], game["black_board_id"]):
            if bid in self.boards and self.boards[bid].get("game_id") == game["game_id"]:
                self.boards[bid]["status"] = "online"
                self.boards[bid]["game_id"] = None
                self.boards[bid]["last_seen"] = now

    def _clock_snapshot_locked(self, game: dict, now: float | None = None) -> tuple[float, float]:
        white_left = float(game.get("white_time_left", game.get("time_control_sec", 600)))
        black_left = float(game.get("black_time_left", game.get("time_control_sec", 600)))
        if game.get("status") == "active":
            current_time = time.time() if now is None else now
            elapsed = max(0.0, current_time - float(game.get("clock_started_at", current_time)))
            if game.get("turn") == "white":
                white_left = max(0.0, white_left - elapsed)
            else:
                black_left = max(0.0, black_left - elapsed)
        return white_left, black_left

    def tick_clocks(self):
        with self.lock:
            for game in self.games.values():
                if game.get("status") == "active":
                    self._expire_clock_locked(game)

    def _expire_clock_locked(self, game: dict, now: float | None = None) -> bool:
        if game.get("status") != "active":
            return False
        current_time = time.time() if now is None else now
        turn = game.get("turn", "white")
        time_key = "white_time_left" if turn == "white" else "black_time_left"
        elapsed = max(0.0, current_time - float(game.get("clock_started_at", current_time)))
        remaining = max(0.0, float(game.get(time_key, game.get("time_control_sec", 600))) - elapsed)
        game[time_key] = remaining
        game["clock_started_at"] = current_time
        if remaining > 0:
            return False

        now_int = int(current_time)
        game["status"] = "finished"
        game["result"] = "0-1" if turn == "white" else "1-0"
        game["result_reason"] = "Tiempo agotado"
        game["last_move_at"] = now_int
        game["draw_offer_by"] = None
        self._apply_elo_locked(game)
        self._release_boards_locked(game, now_int)
        self._on_game_finished_locked(game)
        self._save()
        self.mqtt.publish(
            f"magic/v2/games/{game['game_id']}/events",
            json.dumps({
                "event_type": "game_over",
                "game_id": game["game_id"],
                "board_id": game["white_board_id"] if turn == "white" else game["black_board_id"],
                "result": game["result"],
                "reason": game["result_reason"],
            }),
            qos=1,
        )
        return True

    def _game_summary(self, g: dict) -> dict:
        white_time_left, black_time_left = self._clock_snapshot_locked(g)
        return {
            "game_id": g["game_id"],
            "white_board_id": g["white_board_id"],
            "black_board_id": g["black_board_id"],
            "white_name": g["white_name"],
            "black_name": g["black_name"],
            "white_account_id": g.get("white_account_id"),
            "black_account_id": g.get("black_account_id"),
            "white_elo_before": g.get("white_elo_before"),
            "black_elo_before": g.get("black_elo_before"),
            "white_elo_delta": g.get("white_elo_delta"),
            "black_elo_delta": g.get("black_elo_delta"),
            "white_is_bot": bool(g.get("white_is_bot", False)),
            "black_is_bot": bool(g.get("black_is_bot", False)),
            "bot_level": g.get("bot_level"),
            "rated": bool(g.get("rated", False)),
            "fen": g["fen"],
            "moves": g["moves"],
            "move_count": len(g["moves"]),
            "turn": g["turn"],
            "status": g["status"],
            "result": g["result"],
            "result_reason": g.get("result_reason"),
            "in_check": bool(g.get("in_check", False)),
            "last_move": g.get("last_move"),
            "draw_offer_by": g.get("draw_offer_by"),
            "last_move_at": g.get("last_move_at", g.get("created_at", 0)),
            "time_control_sec": g.get("time_control_sec", 600),
            "white_time_left": white_time_left,
            "black_time_left": black_time_left,
            "tournament_id": g.get("tournament_id"),
            "created_at": g.get("created_at", 0),
        }

    def _game_detail(self, g: dict) -> dict:
        legal: list[str] = []
        if g.get("status") == "active":
            try:
                legal = [m.uci() for m in chess.Board(g["fen"]).legal_moves]
            except Exception:
                legal = []
        white_time_left, black_time_left = self._clock_snapshot_locked(g)
        return {
            **g,
            "white_time_left": white_time_left,
            "black_time_left": black_time_left,
            "move_count": len(g.get("moves", [])),
            "legal_moves": legal,
        }

    def _apply_move_locked(self, game: dict, sender_board_id: str, uci: str, board: chess.Board, move: chess.Move) -> dict:
        now_float = time.time()
        if self._expire_clock_locked(game, now_float):
            return self._game_detail(game)
        san = board.san(move)
        board.push(move)

        now = int(now_float)
        new_fen = board.fen()
        game["moves"].append(uci)
        game.setdefault("san_moves", []).append(san)
        game.setdefault("fens", [chess.STARTING_FEN]).append(new_fen)
        game["fen"] = new_fen
        game["turn"] = "white" if board.turn == chess.WHITE else "black"
        game["in_check"] = board.is_check()
        game["last_move"] = uci
        game["last_move_at"] = now
        game["clock_started_at"] = now_float
        game["draw_offer_by"] = None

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
            self._apply_elo_locked(game)
            self._release_boards_locked(game, now)
            self._on_game_finished_locked(game)

        self._save()
        LOG.info("[%s] %s juega %s (%s)", game["game_id"], sender_board_id, san, uci)
        return self._game_detail(game)

    def _authorize_seat_locked(self, game: dict, seat_board_id: str, token: str | None) -> bool:
        if seat_board_id.startswith("web:"):
            u = self._get_user_by_token_locked(token)
            return bool(u and u["user_key"] == seat_board_id.lower())
        linked = self._find_linked_user_locked(seat_board_id)
        if linked:
            u = self._get_user_by_token_locked(token)
            return bool(u and u["user_key"] == linked["user_key"])
        return True

    def submit_move(self, game_id: str, board_id: str, uci: str, token: str | None = None, internal_bot: bool = False) -> dict:
        clean_bid = (board_id or "").strip()
        clean_uci = (uci or "").strip().lower()
        if not clean_bid or not clean_uci:
            raise ValueError("Faltan board_id o uci")
        if clean_bid.startswith("srv_bot_") and not internal_bot:
            raise PermissionError("Solo el servidor puede mover por un bot integrado")

        with self.lock:
            game = self.games.get(game_id)
            if not game:
                raise KeyError("Partida no encontrada")
            if game["status"] != "active":
                raise RuntimeError("La partida ya ha terminado")
            if self._expire_clock_locked(game):
                raise RuntimeError("Se agotó el tiempo de la partida")

            board = chess.Board(game["fen"])
            expected_board = game["white_board_id"] if board.turn == chess.WHITE else game["black_board_id"]
            if clean_bid != expected_board:
                raise PermissionError(f"No es el turno de {clean_bid} (turno de {expected_board})")
            if not internal_bot and not self._authorize_seat_locked(game, expected_board, token):
                raise PermissionError("Inicia sesión con la cuenta dueña de este tablero para mover")

            try:
                move = chess.Move.from_uci(clean_uci)
            except ValueError as exc:
                raise ValueError(f"UCI inválido: {clean_uci}") from exc

            if move not in board.legal_moves:
                raise ValueError(f"Jugada ilegal: {clean_uci}")

            atomic = build_atomic_actions(board, move)
            move_count = len(game["moves"])
            detail = self._apply_move_locked(game, clean_bid, clean_uci, board, move)
            if len(game["moves"]) == move_count:
                raise RuntimeError("Se agotó el tiempo de la partida")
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
        if detail.get("status") == "active":
            self.bots.schedule_if_needed(game_id)
        return detail

    def resign_game(self, game_id: str, board_id: str, token: str | None = None) -> dict:
        clean_bid = (board_id or "").strip()
        if clean_bid.startswith("srv_bot_"):
            raise PermissionError("No puedes rendir un bot del servidor")
        with self.lock:
            game = self.games.get(game_id)
            if not game:
                raise KeyError("Partida no encontrada")
            if game["status"] != "active":
                raise RuntimeError("La partida ya ha terminado")
            if self._expire_clock_locked(game):
                raise RuntimeError("Se agotó el tiempo de la partida")

            if clean_bid not in (game["white_board_id"], game["black_board_id"]):
                raise PermissionError("No participas en esta partida")
            if not self._authorize_seat_locked(game, clean_bid, token):
                raise PermissionError("Inicia sesión con la cuenta dueña de este tablero para rendirte")

            now = int(time.time())
            game["status"] = "finished"
            game["last_move_at"] = now
            if len(game.get("moves") or []) < 2:
                game["result"] = "*"
                game["result_reason"] = "Partida abortada"
                game["elo_applied"] = True
            else:
                game["result"] = "0-1" if clean_bid == game["white_board_id"] else "1-0"
                game["result_reason"] = "Abandono"
                self._apply_elo_locked(game)

            game["draw_offer_by"] = None
            res_code = game["result"]
            res_reason = game["result_reason"]
            self._release_boards_locked(game, now)
            self._on_game_finished_locked(game)
            self._save()
            detail = self._game_detail(game)

        self.mqtt.publish(
            f"magic/v2/games/{game_id}/events",
            json.dumps({
                "event_type": "game_over",
                "game_id": game_id,
                "board_id": clean_bid,
                "result": res_code,
                "reason": res_reason,
            }),
            qos=1,
        )
        return detail

    def offer_draw(self, game_id: str, board_id: str, token: str | None = None) -> dict:
        clean_bid = (board_id or "").strip()
        if clean_bid.startswith("srv_bot_"):
            raise PermissionError("Los bots no envían ofertas de tablas")
        accept_pending = False
        mqtt_event = None
        detail = None
        with self.lock:
            game = self.games.get(game_id)
            if not game:
                raise KeyError("Partida no encontrada")
            if game["status"] != "active":
                raise RuntimeError("La partida ya ha terminado")
            if self._expire_clock_locked(game):
                raise RuntimeError("Se agotó el tiempo de la partida")
            if clean_bid not in (game["white_board_id"], game["black_board_id"]):
                raise PermissionError("No participas en esta partida")
            if not self._authorize_seat_locked(game, clean_bid, token):
                raise PermissionError("Inicia sesión con la cuenta dueña de este tablero")
            if len(game.get("moves") or []) < 2:
                raise ValueError("Usa Abortar antes de la segunda jugada")

            opp_bid = game["black_board_id"] if clean_bid == game["white_board_id"] else game["white_board_id"]
            if game.get("draw_offer_by") == opp_bid:
                accept_pending = True
            else:
                now = int(time.time())
                if opp_bid.startswith("srv_bot_"):
                    board = chess.Board(game["fen"])
                    bot_color = chess.WHITE if opp_bid == game["white_board_id"] else chess.BLACK
                    eval_stm = _evaluate_board(board)
                    bot_eval = eval_stm if board.turn == bot_color else -eval_stm
                    accept = board.is_insufficient_material() or (len(game.get("moves") or []) >= 16 and bot_eval <= 20)
                    if accept:
                        game["status"] = "finished"
                        game["result"] = "1/2-1/2"
                        game["result_reason"] = "Tablas por acuerdo"
                        game["draw_offer_by"] = None
                        game["last_move_at"] = now
                        self._apply_elo_locked(game)
                        self._release_boards_locked(game, now)
                        self._on_game_finished_locked(game)
                        self._save()
                        detail = self._game_detail(game)
                        detail["draw_status"] = "accepted"
                        mqtt_event = {"event_type": "game_over", "game_id": game_id, "board_id": opp_bid, "result": "1/2-1/2", "reason": "Tablas por acuerdo"}
                    else:
                        game["draw_offer_by"] = None
                        self._save()
                        detail = self._game_detail(game)
                        detail["draw_status"] = "declined"
                        mqtt_event = {"event_type": "draw_declined", "game_id": game_id, "board_id": opp_bid}
                else:
                    game["draw_offer_by"] = clean_bid
                    self._save()
                    detail = self._game_detail(game)
                    detail["draw_status"] = "pending"
                    mqtt_event = {"event_type": "draw_offer", "game_id": game_id, "board_id": clean_bid}

        if accept_pending:
            return self.respond_draw(game_id, clean_bid, accept=True, token=token)
        if mqtt_event:
            self.mqtt.publish(f"magic/v2/games/{game_id}/events", json.dumps(mqtt_event), qos=1)
        return detail

    def respond_draw(self, game_id: str, board_id: str, accept: bool, token: str | None = None) -> dict:
        clean_bid = (board_id or "").strip()
        if clean_bid.startswith("srv_bot_"):
            raise PermissionError("Acción no válida para bots del servidor")
        mqtt_event = None
        with self.lock:
            game = self.games.get(game_id)
            if not game:
                raise KeyError("Partida no encontrada")
            if game["status"] != "active":
                raise RuntimeError("La partida ya ha terminado")
            if self._expire_clock_locked(game):
                raise RuntimeError("Se agotó el tiempo de la partida")
            if clean_bid not in (game["white_board_id"], game["black_board_id"]):
                raise PermissionError("No participas en esta partida")
            if not self._authorize_seat_locked(game, clean_bid, token):
                raise PermissionError("Inicia sesión con la cuenta dueña de este tablero")

            offer_by = game.get("draw_offer_by")
            if not offer_by:
                raise ValueError("No hay oferta de tablas activa")
            if offer_by == clean_bid and accept:
                raise PermissionError("No puedes aceptar tu propia oferta de tablas")

            now = int(time.time())
            game["draw_offer_by"] = None
            if accept:
                game["status"] = "finished"
                game["result"] = "1/2-1/2"
                game["result_reason"] = "Tablas por acuerdo"
                game["last_move_at"] = now
                self._apply_elo_locked(game)
                self._release_boards_locked(game, now)
                self._on_game_finished_locked(game)
                mqtt_event = {"event_type": "game_over", "game_id": game_id, "board_id": clean_bid, "result": "1/2-1/2", "reason": "Tablas por acuerdo"}
            else:
                ev = "draw_cancelled" if offer_by == clean_bid else "draw_declined"
                mqtt_event = {"event_type": ev, "game_id": game_id, "board_id": clean_bid}
            self._save()
            detail = self._game_detail(game)

        if mqtt_event:
            self.mqtt.publish(f"magic/v2/games/{game_id}/events", json.dumps(mqtt_event), qos=1)
        return detail

    def handle_move_event(self, game_id: str, sender_board_id: str, payload: dict):
        uci = (payload.get("uci") or "").strip().lower()
        raw_promo = (payload.get("game_context") or {}).get("promoted_to")
        promo = PROMO_MAP.get(str(raw_promo).strip().lower()) if raw_promo else None
        if not uci:
            moves = (payload.get("atomic_actions") or {}).get("moves") or []
            if moves:
                uci = f"{moves[0]['from']}{moves[0]['to']}".lower()
        if uci and len(uci) == 4 and promo:
            uci += promo
        if not uci:
            return

        need_bot = False
        with self.lock:
            game = self.games.get(game_id)
            if not game or game["status"] != "active":
                return
            if self._expire_clock_locked(game):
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
                need_bot = (game["status"] == "active")
            except Exception as exc:
                LOG.warning("UCI inválido %s: %s", uci, exc)

        if need_bot:
            self.bots.schedule_if_needed(game_id)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return

        try:
            topic = msg.topic
            parts = topic.split("/")
            if topic.startswith("magic/v2/lobby/presence/") and len(parts) == 5:
                bid = parts[4]
                self.register_board(bid, player_name=data.get("player_name"), status=data.get("status", "online"))
            elif topic.startswith("magic/v2/lobby/profile/") and len(parts) == 5:
                bid = parts[4]
                self.register_board(bid, player_name=data.get("player_name"), status=data.get("status", "online"))
            elif topic == "magic/v2/lobby/bot":
                bid = str(data.get("board_id") or "").strip()
                if bid and not bid.lower().startswith(("web:", "srv_bot_")):
                    self.start_bot_match(
                        bid,
                        bot_level=data.get("bot_level") or data.get("level") or "medium",
                        player_name=data.get("player_name"),
                        color=data.get("color") or "random",
                        time_control_sec=_safe_tc(data.get("time_control_sec", 600)),
                    )
            elif topic == "magic/v2/lobby/join":
                bid = str(data.get("board_id") or "").strip()
                if bid and not bid.lower().startswith(("web:", "srv_bot_")):
                    opp = str(data.get("opponent") or "").strip().lower()
                    bot_level = data.get("bot_level") or data.get("level")
                    if opp == "bot" or bot_level:
                        self.start_bot_match(
                            bid,
                            bot_level=bot_level or "medium",
                            player_name=data.get("player_name"),
                            color=data.get("color") or "random",
                            time_control_sec=_safe_tc(data.get("time_control_sec", 600)),
                        )
                    else:
                        self.enqueue_match(bid, player_name=data.get("player_name"), time_control_sec=_safe_tc(data.get("time_control_sec", 600)))
            elif len(parts) in (6, 7) and parts[0] == "magic" and parts[1] == "v2" and parts[2] == "games" and parts[4] == "moves":
                self.handle_move_event(parts[3], parts[5], data)
            elif len(parts) == 5 and parts[:3] == ["magic", "v2", "games"] and parts[4] == "resign":
                bid = str(data.get("board_id") or "").strip()
                if bid and not bid.lower().startswith(("web:", "srv_bot_")):
                    self.resign_game(parts[3], bid)
            elif len(parts) == 6 and parts[:3] == ["magic", "v2", "games"] and parts[4] == "draw":
                bid = str(data.get("board_id") or "").strip()
                if bid and not bid.lower().startswith(("web:", "srv_bot_")):
                    if parts[5] == "offer":
                        self.offer_draw(parts[3], bid)
                    elif parts[5] == "respond":
                        self.respond_draw(parts[3], bid, accept=bool(data.get("accept", False)))
        except Exception as exc:
            LOG.warning("Error procesando mensaje MQTT en %s: %s", msg.topic, exc)


class _RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def check(self, key: str, limit: int, window_sec: float) -> bool:
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            arr = [t for t in self._hits.get(key, ()) if t > cutoff]
            if len(arr) >= limit:
                self._hits[key] = arr
                return False
            arr.append(now)
            self._hits[key] = arr
            if len(self._hits) > 2000:
                stale = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                for k in stale:
                    self._hits.pop(k, None)
            return True


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    if peer in ("127.0.0.1", "::1"):
        real = (request.headers.get("x-real-ip") or "").strip()
        if real:
            return real
    return peer


def _safe_tc(val, default: int = 600) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return max(60, min(7200, n))


_auth_rl = _RateLimiter()

hub = CloudHub()


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.start_mqtt()
    try:
        yield
    finally:
        hub.stop_mqtt()


app = FastAPI(title="Magic Chess Cloud Server", version="2.4.0", lifespan=lifespan)


class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LinkBoardRequest(BaseModel):
    board_id: str


class ProfileUpdate(BaseModel):
    player_name: str


class JoinRequest(BaseModel):
    board_id: str | None = None
    player_name: str | None = None
    time_control_sec: int = 600


class PlayBotRequest(BaseModel):
    bot_level: str = "medium"
    color: str = "random"
    board_id: str | None = None
    player_name: str | None = None
    time_control_sec: int = 600


class LeaveRequest(BaseModel):
    board_id: str | None = None


class MoveRequest(BaseModel):
    board_id: str
    uci: str


class ResignRequest(BaseModel):
    board_id: str | None = None




class BotMatchRequest(BaseModel):
    board_id: str | None = None
    player_name: str | None = None
    bot_level: str = "medium"
    color: str = "random"
    time_control_sec: int = 600


class DrawOfferRequest(BaseModel):
    board_id: str | None = None


class DrawRespondRequest(BaseModel):
    board_id: str | None = None
    accept: bool


class TournamentCreateRequest(BaseModel):
    name: str
    format: str
    time_control_sec: int


class TournamentJoinRequest(BaseModel):
    participant_id: str | None = None


DASHBOARD_HTML_FILE = Path(__file__).with_name("dashboard.html")
DASHBOARD_HTML = DASHBOARD_HTML_FILE.read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index():
    return DASHBOARD_HTML


@app.get("/api/health")
def health():
    hub.tick_clocks()
    with hub.lock:
        return {
            "status": "ok",
            "mqtt_connected": hub.mqtt_connected,
            "mqtt_port": MQTT_PORT,
            "stockfish_available": bool(hub.bots.sf_path),
            "boards_count": len(hub.boards),
            "users_count": sum(1 for u in hub.users.values() if u.get("auth_type") in ("web", "device")),
            "queue_size": len(hub.queue),
            "active_games": sum(1 for g in hub.games.values() if g["status"] == "active"),
            "server_time": int(time.time()),
        }


@app.get("/api/bots")
def list_bots():
    return hub.bots.catalog()


@app.get("/api/lobby")
def lobby():
    hub.tick_clocks()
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
            "bots": hub.bots.catalog(),
            "server_time": int(time.time()),
        }


@app.get("/api/leaderboard")
def leaderboard():
    return hub.get_leaderboard()


@app.get("/api/tournaments")
def list_tournaments():
    hub.tick_clocks()
    with hub.lock:
        tournaments = sorted(
            hub.tournaments.values(),
            key=lambda tournament: tournament.get("created_at", 0),
            reverse=True,
        )
        return {"tournaments": copy.deepcopy(tournaments)}


@app.get("/api/tournaments/{tournament_id}")
def get_tournament(tournament_id: str):
    hub.tick_clocks()
    with hub.lock:
        tournament = hub.tournaments.get(tournament_id)
        if not tournament:
            raise HTTPException(status_code=404, detail="Torneo no encontrado")
        return copy.deepcopy(tournament)


@app.post("/api/tournaments")
def post_tournament(req: TournamentCreateRequest, authorization: str | None = Header(default=None)):
    user = hub.get_user_by_token(extract_bearer_token(authorization))
    if not user:
        raise HTTPException(status_code=401, detail="Inicia sesión para crear un torneo")
    try:
        return hub.create_tournament(req.name, req.format, req.time_control_sec, user["user_key"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/tournaments/{tournament_id}/join")
def join_tournament(
    tournament_id: str,
    req: TournamentJoinRequest | None = None,
    authorization: str | None = Header(default=None),
):
    try:
        return hub.add_tournament_participant(
            tournament_id,
            req.participant_id if req else None,
            extract_bearer_token(authorization),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/tournaments/{tournament_id}/start_round")
def start_tournament_round(
    tournament_id: str,
    authorization: str | None = Header(default=None),
):
    try:
        return hub.start_tournament_round(
            tournament_id,
            extract_bearer_token(authorization),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/register")
def auth_register(req: RegisterRequest, request: Request):
    ip = _client_ip(request)
    if not _auth_rl.check(f"reg:{ip}", 5, 600):
        raise HTTPException(status_code=429, detail="Demasiados registros recientes. Intenta más tarde.")
    try:
        token, user = hub.register_web_user(req.username, req.password, req.display_name)
        return {"token": token, "user": user}
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/login")
def auth_login(req: LoginRequest, request: Request):
    ip = _client_ip(request)
    if not _auth_rl.check(f"login:{ip}", 15, 60) or not _auth_rl.check(f"login_u:{ip}:{(req.username or '').strip().lower()}", 8, 60):
        raise HTTPException(status_code=429, detail="Demasiados intentos. Espera un minuto.")
    try:
        token, user = hub.login_web_user(req.username, req.password)
        return {"token": token, "user": user}
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/auth/logout")
def auth_logout(authorization: str | None = Header(default=None)):
    hub.logout_token(extract_bearer_token(authorization))
    return {"status": "ok"}


@app.get("/api/auth/me")
def auth_me(authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Sesión inválida o caducada")
    return {"user": user}


@app.post("/api/auth/link-board")
def auth_link_board(req: LinkBoardRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return {"user": hub.link_board(token, req.board_id)}
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/unlink-board")
def auth_unlink_board(req: LinkBoardRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return {"user": hub.unlink_board(token, req.board_id)}
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/boards/{board_id}/profile")
def update_profile(board_id: str, req: ProfileUpdate, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    with hub.lock:
        linked = hub._find_linked_user_locked(board_id)
        if linked:
            u = hub._get_user_by_token_locked(token)
            if not u or u["user_key"] != linked["user_key"]:
                raise HTTPException(status_code=403, detail="Este tablero está vinculado a una cuenta registrada")
    rec = hub.register_board(board_id, player_name=req.player_name, status="online")
    hub.mqtt.publish(
        f"magic/v2/lobby/presence/{board_id}",
        json.dumps({"event_type": "presence", **rec}),
        qos=1,
        retain=True,
    )
    return rec


@app.post("/api/lobby/join")
def join_lobby(req: JoinRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip()

    try:
        if not bid:
            if not user:
                raise HTTPException(status_code=400, detail="Indica board_id o inicia sesión")
            return hub.enqueue_match(user["user_key"], player_name=user["display_name"], time_control_sec=req.time_control_sec)

        if bid.startswith("srv_bot_"):
            raise HTTPException(status_code=400, detail="board_id reservado")
        if bid.startswith("web:"):
            if not user or user["user_key"] != bid.lower():
                raise HTTPException(status_code=401, detail="Sesión requerida para buscar partida con esta cuenta web")
            return hub.enqueue_match(user["user_key"], player_name=user["display_name"], time_control_sec=req.time_control_sec)

        with hub.lock:
            linked = hub._find_linked_user_locked(bid)
            if linked and (not user or user["user_key"] != linked["user_key"]):
                raise HTTPException(status_code=403, detail="Este tablero está vinculado a una cuenta registrada")
        return hub.enqueue_match(bid, player_name=req.player_name, time_control_sec=req.time_control_sec)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/lobby/bot")
def play_vs_bot(req: BotMatchRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip()

    try:
        if not bid:
            if not user:
                raise HTTPException(status_code=400, detail="Indica board_id o inicia sesión")
            return hub.start_bot_match(
                user["user_key"],
                player_name=user["display_name"],
                bot_level=req.bot_level,
                color=req.color,
                time_control_sec=req.time_control_sec,
            )

        if bid.startswith("srv_bot_"):
            raise HTTPException(status_code=400, detail="board_id reservado")
        if bid.startswith("web:"):
            if not user or user["user_key"] != bid.lower():
                raise HTTPException(status_code=401, detail="Sesión requerida para jugar con esta cuenta web")
            return hub.start_bot_match(
                user["user_key"],
                player_name=user["display_name"],
                bot_level=req.bot_level,
                color=req.color,
                time_control_sec=req.time_control_sec,
            )

        with hub.lock:
            linked = hub._find_linked_user_locked(bid)
            if linked and (not user or user["user_key"] != linked["user_key"]):
                raise HTTPException(status_code=403, detail="Este tablero está vinculado a una cuenta registrada")
        return hub.start_bot_match(
            bid,
            player_name=req.player_name,
            bot_level=req.bot_level,
            color=req.color,
            time_control_sec=req.time_control_sec,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/lobby/leave")
def leave_lobby(req: LeaveRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip() or (user["user_key"] if user else "")
    if not bid:
        raise HTTPException(status_code=400, detail="Indica board_id o inicia sesión")
    if bid.startswith("web:") and (not user or user["user_key"] != bid.lower()):
        raise HTTPException(status_code=401, detail="Sesión requerida")
    return hub.leave_queue(bid)


@app.get("/api/games/{game_id}")
def get_game(game_id: str):
    with hub.lock:
        game = hub.games.get(game_id)
        if not game:
            raise HTTPException(status_code=404, detail="Partida no encontrada")
        hub._expire_clock_locked(game)
        return hub._game_detail(game)


@app.post("/api/games/{game_id}/move")
def post_move(game_id: str, req: MoveRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    try:
        return hub.submit_move(game_id, req.board_id, req.uci, token=token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/games/{game_id}/resign")
def post_resign(game_id: str, req: ResignRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip() or (user["user_key"] if user else "")
    try:
        return hub.resign_game(game_id, bid, token=token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/games/{game_id}/draw/offer")
def post_draw_offer(game_id: str, req: DrawOfferRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip() or (user["user_key"] if user else "")
    try:
        return hub.offer_draw(game_id, bid, token=token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/games/{game_id}/draw/respond")
def post_draw_respond(game_id: str, req: DrawRespondRequest, authorization: str | None = Header(default=None)):
    token = extract_bearer_token(authorization)
    user = hub.get_user_by_token(token)
    bid = (req.board_id or "").strip() or (user["user_key"] if user else "")
    try:
        return hub.respond_draw(game_id, bid, accept=req.accept, token=token)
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
