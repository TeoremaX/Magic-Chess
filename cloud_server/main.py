"""Servidor Central Magic Chess v2.4.0 (Bots en servidor + Auth/Elo + Web Visual + MQTT)."""
from __future__ import annotations

from contextlib import asynccontextmanager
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

    def resume_active_games(self):
        with self.hub.lock:
            gids = [gid for gid, g in self.hub.games.items() if g.get("status") == "active"]
        for gid in gids:
            self.schedule_if_needed(gid)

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

    def _create_match(
        self,
        board_a: str,
        board_b: str,
        time_control_sec: int = 600,
        fixed_colors: bool = False,
        bot_level: str | None = None,
    ) -> dict:
        if fixed_colors:
            white_id, black_id = board_a, board_b
        else:
            white_id, black_id = (board_a, board_b) if random.random() < 0.5 else (board_b, board_a)

        game_id = f"game-{uuid4().hex[:8]}"
        board = chess.Board()
        now = int(time.time())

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

    def _game_summary(self, g: dict) -> dict:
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
DASHBOARD_HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Magic Chess — Bots, Espectador y Ranking Elo</title>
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
    --purple: #c084fc;
    --purple-bg: rgba(168, 85, 247, 0.16);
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
  .wrap { max-width: 1300px; margin: 0 auto; padding: 16px 18px 40px; }

  header {
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; flex-wrap: wrap;
    padding-bottom: 14px; margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-icon {
    width: 40px; height: 40px; border-radius: 10px;
    background: linear-gradient(135deg, #1e293b, #0f172a);
    border: 1px solid var(--border-hi);
    display: grid; place-items: center; flex-shrink: 0;
  }
  .brand h1 { margin: 0; font-size: 1.2rem; letter-spacing: -0.02em; }
  .brand p { margin: 2px 0 0; font-size: 0.79rem; color: var(--muted); }
  .kpis { display: flex; gap: 7px; flex-wrap: wrap; align-items: center; }
  .pill {
    display: inline-flex; align-items: center; gap: 7px;
    padding: 5px 10px; border-radius: 999px;
    font-size: 0.76rem; font-weight: 600;
    background: var(--panel); border: 1px solid var(--border);
    font-variant-numeric: tabular-nums;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); display: inline-block; flex-shrink: 0; }
  .dot.ok { background: var(--emerald); box-shadow: 0 0 8px var(--emerald); }
  .dot.warn { background: var(--amber); box-shadow: 0 0 8px var(--amber); }
  .dot.err { background: var(--rose); box-shadow: 0 0 8px var(--rose); }
  .dot.pulse { animation: pulse 1.6s infinite; }
  @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }

  .layout { display: grid; grid-template-columns: minmax(0, 1fr) 410px; gap: 18px; align-items: start; }
  @media (max-width: 1020px) { .layout { grid-template-columns: 1fr; } }
  .stack { display: flex; flex-direction: column; gap: 14px; }
  .card {
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 14px; padding: 14px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.25);
  }
  .card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
  .card-title { margin: 0; font-size: 0.82rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }

  .stage { display: flex; flex-direction: column; gap: 10px; align-items: center; }
  .stage-bar {
    width: 100%; max-width: 590px;
    display: flex; align-items: center; justify-content: space-between;
    gap: 10px; padding: 8px 13px;
    background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px;
  }
  .player-info { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .color-swatch { width: 14px; height: 14px; border-radius: 4px; flex-shrink: 0; border: 1px solid #475569; }
  .color-swatch.w { background: #f8fafc; }
  .color-swatch.b { background: #0f172a; border-color: #94a3b8; }
  .player-name { font-weight: 700; font-size: 0.92rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: flex; align-items: center; gap: 6px; }
  .player-id { font-family: var(--mono); font-size: 0.72rem; color: var(--muted); }
  .elo-chip {
    font-family: var(--mono); font-size: 0.72rem; font-weight: 700;
    padding: 1px 6px; border-radius: 6px;
    background: rgba(148, 163, 184, 0.14); color: #cbd5e1;
  }
  .elo-delta { font-family: var(--mono); font-size: 0.72rem; font-weight: 700; }
  .elo-delta.pos { color: #6ee7b7; }
  .elo-delta.neg { color: #fda4af; }
  .turn-chip {
    font-size: 0.72rem; font-weight: 700; padding: 3px 9px; border-radius: 999px;
    background: var(--sky-bg); color: var(--sky); border: 1px solid rgba(56, 189, 248, 0.35);
    white-space: nowrap;
  }
  .turn-chip.mine { background: var(--emerald-bg); color: #6ee7b7; border-color: rgba(16, 185, 129, 0.45); }
  .turn-chip.check { background: var(--rose-bg); color: #fda4af; border-color: rgba(244, 63, 94, 0.45); }

  .play-hint {
    width: 100%; max-width: 590px;
    padding: 7px 12px; border-radius: 8px;
    font-size: 0.78rem; color: var(--muted);
    background: rgba(13, 21, 38, 0.7); border: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  }
  .play-hint.my-turn {
    color: #a7f3d0; background: var(--emerald-bg); border-color: rgba(16, 185, 129, 0.45);
    font-weight: 600;
  }
  .play-hint.premove-set {
    color: #fecdd3; background: var(--rose-bg); border-color: rgba(244, 63, 94, 0.45);
    font-weight: 600;
  }

  .board-frame {
    position: relative; width: 100%; max-width: 590px; aspect-ratio: 1 / 1;
    border-radius: 10px; overflow: hidden;
    border: 2px solid var(--border-hi);
    box-shadow: 0 18px 40px rgba(0, 0, 0, 0.45);
    background: var(--sq-dark);
    user-select: none;
  }
  .board-grid {
    position: relative; z-index: 1;
    width: 100%; height: 100%;
    display: grid; grid-template-columns: repeat(8, 1fr); grid-template-rows: repeat(8, 1fr);
    user-select: none;
  }
  .arrows-svg {
    position: absolute; inset: 0; z-index: 3;
    width: 100%; height: 100%;
    pointer-events: none;
  }
  .sq { position: relative; display: flex; align-items: center; justify-content: center; user-select: none; }
  .sq.light { background-color: var(--sq-light); color: #334155; }
  .sq.dark { background-color: var(--sq-dark); color: #e2e8f0; }
  .sq.hl.light { background-color: var(--sq-hl-light); }
  .sq.hl.dark { background-color: var(--sq-hl-dark); }
  .sq.premove {
    background-image: linear-gradient(rgba(244, 63, 94, 0.42), rgba(244, 63, 94, 0.42));
    box-shadow: inset 0 0 0 2px rgba(251, 113, 133, 0.8);
  }
  .sq.annot-orange { background-image: linear-gradient(rgba(245, 158, 11, 0.52), rgba(245, 158, 11, 0.52)); }
  .sq.annot-green  { background-image: linear-gradient(rgba(16, 185, 129, 0.50), rgba(16, 185, 129, 0.50)); }
  .sq.annot-red    { background-image: linear-gradient(rgba(244, 63, 94, 0.52), rgba(244, 63, 94, 0.52)); }
  .sq.annot-blue   { background-image: linear-gradient(rgba(56, 189, 248, 0.50), rgba(56, 189, 248, 0.50)); }
  .sq.playable { cursor: pointer; }
  .sq.dragging-origin svg { opacity: 0.25; }
  .sq.selected::before {
    content: ""; position: absolute; inset: 0; z-index: 0;
    background: rgba(16, 185, 129, 0.34);
    box-shadow: inset 0 0 0 3px #10b981;
  }
  .sq.selected.pm-sel::before {
    background: rgba(244, 63, 94, 0.32);
    box-shadow: inset 0 0 0 3px #f43f5e;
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
  .sq.target.pm-dot::after { background: rgba(190, 18, 60, 0.52); }
  .sq.target.pm-dot.capture::after { background: transparent; border-color: rgba(190, 18, 60, 0.55); }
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

  #drag-ghost {
    position: fixed; pointer-events: none; z-index: 100;
    width: 68px; height: 68px; transform: translate(-50%, -50%);
    filter: drop-shadow(0 8px 14px rgba(0, 0, 0, 0.5));
    display: none;
  }
  #drag-ghost svg { width: 100%; height: 100%; }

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
    width: 100%; max-width: 590px;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
  }
  .btn-row { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  button {
    font: inherit; font-size: 0.8rem; font-weight: 600;
    padding: 6px 11px; border-radius: 8px;
    border: 1px solid var(--border-hi);
    background: var(--panel-2); color: var(--text);
    cursor: pointer; transition: background 0.12s, border-color 0.12s, transform 0.08s;
  }
  button:hover:not(:disabled) { background: #23334e; border-color: #4d6b91; }
  button:disabled { opacity: 0.4; cursor: default; }
  button.primary { background: #0284c7; border-color: #38bdf8; color: #fff; }
  button.primary:hover:not(:disabled) { background: #0369a1; }
  button.accent { background: linear-gradient(135deg, #7c3aed, #0284c7); border-color: #a78bfa; color: #fff; }
  button.accent:hover:not(:disabled) { filter: brightness(1.08); }
  button.danger { background: var(--rose-bg); border-color: rgba(244, 63, 94, 0.45); color: #fda4af; }
  button.danger:hover:not(:disabled) { background: rgba(244, 63, 94, 0.28); }
  button.live-btn.active { background: var(--emerald-bg); border-color: var(--emerald); color: #6ee7b7; }
  button.tab-btn { flex: 1; padding: 7px 8px; font-size: 0.8rem; border-radius: 8px; }
  button.tab-btn.active { background: #0284c7; border-color: #38bdf8; color: #fff; }

  .bot-grid {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px;
  }
  .bot-card {
    text-align: left; padding: 8px 10px; border-radius: 10px;
    background: #0d1526; border: 1px solid var(--border);
    display: flex; flex-direction: column; gap: 3px;
  }
  .bot-card:hover { background: #162238; border-color: var(--border-hi); }
  .bot-card.selected {
    background: rgba(124, 58, 237, 0.16);
    border-color: #a78bfa;
    box-shadow: 0 0 0 1px rgba(167, 139, 250, 0.4);
  }
  .bot-card-top { display: flex; align-items: center; justify-content: space-between; gap: 4px; width: 100%; }
  .bot-card-name { font-size: 0.8rem; font-weight: 700; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .bot-card-elo { font-family: var(--mono); font-size: 0.72rem; font-weight: 700; color: #d8b4fe; }
  .bot-card-sub { font-size: 0.69rem; color: var(--muted); font-family: var(--mono); }

  .color-picker { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
  .color-btn {
    padding: 6px 8px; font-size: 0.77rem; display: flex; align-items: center; justify-content: center; gap: 6px;
    background: #0d1526; border: 1px solid var(--border);
  }
  .color-btn.active { background: var(--sky-bg); border-color: var(--sky); color: #e0f2fe; }
  .mini-swatch { width: 11px; height: 11px; border-radius: 3px; border: 1px solid #64748b; display: inline-block; }
  .mini-swatch.w { background: #f8fafc; }
  .mini-swatch.b { background: #0f172a; }
  .mini-swatch.r { background: linear-gradient(135deg, #f8fafc 50%, #0f172a 50%); }

  .board-legend {
    width: 100%; max-width: 590px;
    font-size: 0.72rem; color: var(--muted);
    display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between;
  }
  .toggle-lbl { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; font-size: 0.77rem; color: var(--text); }
  .toggle-lbl input { width: auto; margin: 0; accent-color: #f43f5e; }

  .status-line {
    width: 100%; max-width: 590px;
    display: flex; align-items: center; justify-content: space-between;
    gap: 10px; font-size: 0.8rem; color: var(--muted); font-family: var(--mono);
  }

  .badge {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 2px 8px; border-radius: 999px;
    font-size: 0.7rem; font-weight: 700; white-space: nowrap;
  }
  .badge.live { background: var(--emerald-bg); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }
  .badge.fin { background: rgba(148, 163, 184, 0.14); color: #cbd5e1; border: 1px solid #334155; }
  .badge.search { background: var(--amber-bg); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.35); }
  .badge.online { background: var(--sky-bg); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.35); }
  .badge.off { background: rgba(100, 116, 139, 0.15); color: #94a3b8; border: 1px solid #334155; }
  .badge.bot { background: var(--purple-bg); color: #d8b4fe; border: 1px solid rgba(168, 85, 247, 0.35); }

  .moves-box {
    max-height: 200px; overflow-y: auto;
    border: 1px solid var(--border); border-radius: 8px;
    background: #0d1526; font-family: var(--mono); font-size: 0.82rem;
    font-variant-numeric: tabular-nums;
  }
  .move-row { display: grid; grid-template-columns: 36px 1fr 1fr; border-bottom: 1px solid rgba(37, 51, 74, 0.5); }
  .move-row:last-child { border-bottom: none; }
  .move-num { padding: 4px 8px; color: var(--muted); text-align: right; background: rgba(255, 255, 255, 0.02); }
  .move-cell { padding: 4px 10px; cursor: pointer; border-radius: 4px; margin: 1px; }
  .move-cell:hover { background: #1e2d47; }
  .move-cell.active { background: #0369a1; color: #fff; font-weight: 700; }
  .empty-note { padding: 12px; text-align: center; color: var(--muted); font-size: 0.8rem; }

  .lb-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; font-variant-numeric: tabular-nums; }
  .lb-table th { text-align: left; font-size: 0.7rem; color: var(--muted); text-transform: uppercase; padding: 4px 6px; border-bottom: 1px solid var(--border); }
  .lb-table td { padding: 6px; border-bottom: 1px solid rgba(37, 51, 74, 0.45); }
  .lb-table tr:last-child td { border-bottom: none; }
  .lb-table td.num, .lb-table th.num { text-align: right; font-family: var(--mono); }
  .lb-rank { color: var(--muted); font-family: var(--mono); width: 24px; }
  .lb-me { background: rgba(56, 189, 248, 0.08); }

  .profile-box { display: flex; flex-direction: column; gap: 9px; }
  .profile-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .profile-stats { display: flex; gap: 8px; flex-wrap: wrap; font-family: var(--mono); font-size: 0.76rem; color: var(--muted); }
  .chip-list { display: flex; gap: 6px; flex-wrap: wrap; }
  .board-chip {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 8px; border-radius: 999px; font-family: var(--mono); font-size: 0.72rem;
    background: var(--sky-bg); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.35);
  }
  .board-chip button {
    border: none; background: transparent; color: #fda4af;
    padding: 0 2px; font-size: 0.82rem; line-height: 1;
  }

  .list { display: flex; flex-direction: column; gap: 7px; }
  .match-item {
    display: flex; flex-direction: column; gap: 4px;
    padding: 9px 11px; border-radius: 10px;
    background: var(--panel-2); border: 1px solid var(--border);
    cursor: pointer; transition: border-color 0.12s, background 0.12s;
  }
  .match-item:hover { border-color: var(--border-hi); background: #1d2a42; }
  .match-item.selected { border-color: var(--sky); background: rgba(56, 189, 248, 0.08); }
  .match-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .match-names { font-weight: 700; font-size: 0.84rem; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .match-meta { display: flex; justify-content: space-between; font-size: 0.72rem; color: var(--muted); font-family: var(--mono); }

  .board-row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 7px 10px; border-radius: 8px;
    background: rgba(13, 21, 38, 0.7); border: 1px solid var(--border);
  }
  .board-row.dim { opacity: 0.6; }
  .board-row-left { min-width: 0; }
  .board-row-name { font-weight: 600; font-size: 0.83rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .board-row-sub { font-family: var(--mono); font-size: 0.71rem; color: var(--muted); }
  details summary { cursor: pointer; font-size: 0.77rem; color: var(--muted); margin-top: 4px; user-select: none; }
  details summary:hover { color: var(--text); }

  .form-grid { display: flex; flex-direction: column; gap: 8px; }
  .inline-form { display: flex; gap: 6px; }
  .field-lbl { font-size: 0.72rem; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; }
  input, select {
    font: inherit; font-size: 0.83rem; padding: 7px 10px; border-radius: 8px;
    border: 1px solid var(--border-hi); background: #0d1526; color: var(--text); width: 100%;
  }
  input:focus, select:focus { outline: none; border-color: var(--sky); }
  .feedback { font-size: 0.76rem; color: var(--emerald); min-height: 15px; }
  .feedback.err { color: #fda4af; }
  .toast {
    position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
    background: #1e293b; border: 1px solid var(--border-hi); color: #fff;
    padding: 8px 16px; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
    opacity: 0; pointer-events: none; transition: opacity 0.2s; z-index: 60;
  }
  .toast.show { opacity: 1; }
  @media (max-width: 520px) {
    .wrap { padding: 12px 10px 32px; }
    .card { padding: 12px; }
  }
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
        <p>Bots integrados en Azure, juego con tableros ESP32/web y ranking Elo</p>
      </div>
    </div>
    <div class="kpis">
      <span class="pill"><span id="mqtt-dot" class="dot"></span><span id="mqtt-text">MQTT...</span></span>
      <span class="pill"><span id="sf-dot" class="dot"></span><span id="sf-text">Motor...</span></span>
      <span class="pill">Tableros <strong id="kpi-boards">0</strong></span>
      <span class="pill">En cola <strong id="kpi-queue">0</strong></span>
      <span class="pill">En vivo <strong id="kpi-active">0</strong></span>
    </div>
  </header>

  <main class="layout">
    <!-- Left: Interactive Board -->
    <section class="card">
      <div class="stage">
        <div class="status-line" style="flex-wrap:wrap">
          <span id="game-badge"><span class="badge off">Sin partida</span></span>
          <div class="btn-row" style="margin-left:auto">
            <span id="game-meta">—</span>
            <button id="btn-draw" style="display:none;padding:3px 9px;font-size:0.74rem;font-family:var(--sans)">Tablas</button>
            <button id="btn-resign" class="danger" style="display:none;padding:3px 9px;font-size:0.74rem;font-family:var(--sans)">Rendirse</button>
          </div>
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

        <div class="board-frame" id="board-frame">
          <div id="board" class="board-grid" role="img" aria-label="Tablero de ajedrez"></div>
          <svg id="arrows-svg" class="arrows-svg" viewBox="0 0 800 800" aria-hidden="true"></svg>
          <div id="empty-banner" class="empty-banner">
            <h2>Elige tu partida</h2>
            <p>Selecciona un bot en <strong>Jugar ahora</strong> (sin necesidad de terminal) o busca rival humano desde web o ESP32.</p>
          </div>
          <div id="promo-overlay" class="promo-overlay" style="display:none">
            <div class="promo-box">
              <div style="font-weight:700;font-size:0.9rem" id="promo-title">Elige pieza de coronación</div>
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
            <button id="btn-prev" title="Jugada anterior (←)" aria-label="Anterior">&lt;</button>
            <button id="btn-next" title="Jugada siguiente (→)" aria-label="Siguiente">&gt;</button>
            <button id="btn-live" class="live-btn active" title="Ir al directo">En directo</button>
          </div>
          <div class="btn-row">
            <label class="toggle-lbl" title="Permitir anticipar jugada en el turno rival">
              <input id="chk-premove" type="checkbox" checked> Premove
            </label>
            <button id="btn-flip" title="Girar tablero (tecla F)">Girar</button>
            <button id="btn-copy-link" title="Copiar enlace directo">Enlace</button>
            <button id="btn-copy-fen" title="Copiar FEN actual">FEN</button>
          </div>
        </div>

        <div class="board-legend">
          <span><strong>Clic der.</strong> casilla / flecha (<code>Shift</code> verde · <code>Ctrl</code> rojo · <code>Alt</code> azul)</span>
          <span><strong>Clic izq.</strong> limpia · <code>Esc</code> cancela premove</span>
        </div>
      </div>
    </section>

    <!-- Right: Sidebar -->
    <aside class="stack">
      <!-- Visual Play Center: Bots & PvP -->
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Jugar ahora</h2>
          <span id="play-engine-chip" class="badge bot">Servidor</span>
        </div>

        <div class="btn-row" style="margin-bottom:10px">
          <button id="ptab-bot" class="tab-btn active">Contra Bot</button>
          <button id="ptab-human" class="tab-btn">Contra Persona</button>
        </div>

        <!-- Shared player/board selector -->
        <div id="play-target-logged" class="form-grid" style="display:none;margin-bottom:10px">
          <label class="field-lbl" for="play-target-select">Jugar con</label>
          <select id="play-target-select"></select>
          <input id="play-custom-bid" placeholder="board_id de tu ESP32 (ej. board_01)" style="display:none">
        </div>
        <div id="play-target-guest" class="form-grid" style="margin-bottom:10px">
          <div class="inline-form">
            <input id="bid" placeholder="board_id (ej. board_01)" value="board_01" style="flex:1">
            <input id="pname" placeholder="Nombre (opcional)" style="flex:1">
          </div>
        </div>

        <!-- Bot panel -->
        <div id="panel-bot" class="form-grid">
          <div class="field-lbl">Elige rival (sin terminal)</div>
          <div id="bot-grid" class="bot-grid">
            <div class="empty-note" style="grid-column:1/-1">Cargando bots...</div>
          </div>

          <div class="field-lbl" style="margin-top:2px">Color</div>
          <div class="color-picker">
            <button type="button" class="color-btn" data-color="white"><span class="mini-swatch w"></span>Blancas</button>
            <button type="button" class="color-btn active" data-color="random"><span class="mini-swatch r"></span>Azar</button>
            <button type="button" class="color-btn" data-color="black"><span class="mini-swatch b"></span>Negras</button>
          </div>

          <button id="btn-play-bot" class="accent" style="padding:9px 12px;font-size:0.86rem">¡Jugar contra Bot!</button>
        </div>

        <!-- Human PvP panel -->
        <div id="panel-human" class="form-grid" style="display:none">
          <div class="btn-row">
            <button id="btn-join" class="primary" style="flex:1">Buscar rival</button>
            <button id="btn-leave" style="display:none">Cancelar cola</button>
          </div>
          <button id="btn-save-name" style="font-size:0.76rem">Guardar nombre del board_id</button>
        </div>

        <div id="play-fb" class="feedback" style="margin-top:6px"></div>
      </div>

      <!-- Moves -->
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Jugadas</h2>
          <span id="ply-indicator" class="player-id">0 / 0</span>
        </div>
        <div id="moves-box" class="moves-box">
          <div class="empty-note">Sin movimientos todavía.</div>
        </div>
      </div>

      <!-- Elo Leaderboard -->
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Clasificación Elo</h2>
          <span class="player-id">K = 32</span>
        </div>
        <div id="lb-wrap">
          <div class="empty-note">Sin jugadores registrados aún.</div>
        </div>
        <details id="lb-bots-wrap" style="display:none">
          <summary id="lb-bots-summary">Bots de referencia (Elo fijo)</summary>
          <div id="lb-bots" style="margin-top:6px"></div>
        </details>
      </div>

      <!-- Games -->
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Partidas</h2>
          <button id="btn-refresh" style="padding:4px 9px;font-size:0.74rem">Actualizar</button>
        </div>
        <div id="games-list" class="list">
          <div class="empty-note">No hay partidas registradas.</div>
        </div>
      </div>

      <!-- Boards -->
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

      <!-- Optional Web Account Card -->
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">Cuenta Web (opcional)</h2>
          <span id="auth-status-chip" class="badge off">Sin sesión</span>
        </div>

        <div id="auth-logged-out">
          <details>
            <summary>Entrar o registrarse (para fijar tu usuario web)</summary>
            <div class="form-grid" style="margin-top:10px">
              <div class="btn-row">
                <button id="tab-login" class="tab-btn active">Entrar</button>
                <button id="tab-register" class="tab-btn">Registrarse</button>
              </div>
              <input id="auth-user" placeholder="Usuario (ej. Joel)" autocomplete="username">
              <input id="auth-display" placeholder="Nombre visible (opcional)" style="display:none">
              <input id="auth-pass" type="password" placeholder="Contraseña" autocomplete="current-password">
              <button id="btn-auth-submit" class="primary">Iniciar sesión</button>
              <div id="auth-fb" class="feedback"></div>
            </div>
          </details>
        </div>

        <div id="auth-logged-in" class="profile-box" style="display:none">
          <div class="profile-top">
            <div style="min-width:0">
              <div class="player-name" id="me-name">—</div>
              <div class="player-id" id="me-handle">—</div>
            </div>
            <div class="btn-row">
              <span class="elo-chip" id="me-elo" style="font-size:0.84rem;padding:4px 9px;color:#fff;background:#0369a1">1200</span>
              <button id="btn-logout" style="padding:5px 9px;font-size:0.74rem">Salir</button>
            </div>
          </div>
          <div class="profile-stats" id="me-stats">0V · 0E · 0D</div>
          <details>
            <summary>Vincular tablero físico ESP32</summary>
            <div class="form-grid" style="margin-top:8px">
              <div class="inline-form">
                <input id="link-bid" placeholder="board_id (ej. board_01)">
                <button id="btn-link-board">Vincular</button>
              </div>
              <div id="linked-boards-list" class="chip-list"></div>
            </div>
          </details>
          <div id="me-fb" class="feedback"></div>
        </div>
      </div>
    </aside>
  </main>
</div>
<div id="drag-ghost"></div>
<div id="toast" class="toast"></div>

<script>
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const FILES = "abcdefgh";
const STALE_SEC = 1800;

const ANNOT_COLORS = {
  orange: { stroke: "#f59e0b", cls: "annot-orange" },
  green:  { stroke: "#10b981", cls: "annot-green" },
  red:    { stroke: "#f43f5e", cls: "annot-red" },
  blue:   { stroke: "#38bdf8", cls: "annot-blue" },
};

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
  try { return localStorage.getItem(key) ?? fallback; } catch (_) { return fallback; }
}
function savePref(key, val) {
  try { localStorage.setItem(key, val); } catch (_) {}
}

const S = {
  token: loadPref("mc_auth_token", ""),
  user: null,
  authMode: "login",
  playTab: "bot",
  guestBoardId: loadPref("mc_board_id", "board_01"),
  botCatalog: [],
  stockfishAvailable: false,
  selectedBotId: loadPref("mc_bot_level", "sf_1000"),
  botColor: loadPref("mc_bot_color", "random"),
  selectedGameId: new URLSearchParams(location.search).get("game") || null,
  currentGame: null,
  games: [],
  boards: [],
  leaderboard: { players: [], bots: [] },
  serverTime: Math.floor(Date.now() / 1000),
  flipped: false,
  autoFlippedGameId: null,
  viewPly: 0,
  liveMode: true,
  premoveEnabled: loadPref("mc_premove_on", "1") !== "0",
  selectedSq: null,
  premove: null,
  pendingPromo: null,
  sendingMove: false,
  arrows: new Map(),
  highlights: new Map(),
  rightDrag: null,
  leftDrag: null,
  lastBoardKey: "",
  lastMovesKey: "",
  lastBotsKey: "",
  lastTargetKey: "",
  lastGameLenSeen: {},
  pollBusy: false,
  lastLobbySync: 0,
};

const $ = id => document.getElementById(id);
$("bid").value = S.guestBoardId;
$("pname").value = loadPref("mc_player_name", "");
$("chk-premove").checked = S.premoveEnabled;

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}
function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2300);
}
function relTime(ts) {
  if (!ts) return "nunca";
  const d = Math.max(0, S.serverTime - ts);
  if (d < 60) return `hace ${d} s`;
  if (d < 3600) return `hace ${Math.floor(d / 60)} min`;
  if (d < 86400) return `hace ${Math.floor(d / 3600)} h`;
  return `hace ${Math.floor(d / 86400)} d`;
}
function authHeaders(extra = {}) {
  const h = { ...extra };
  if (S.token) h["Authorization"] = "Bearer " + S.token;
  return h;
}
function scrollMoveIntoBox(el) {
  let box = el.parentElement;
  while (box && box !== document.body && box !== document.documentElement) {
    const cs = getComputedStyle(box);
    if ((cs.overflowY === "auto" || cs.overflowY === "scroll") && box.clientHeight > 0 && box.scrollHeight > box.clientHeight) {
      const rowIdx = el.parentElement && typeof el.parentElement.rowIndex === "number" ? el.parentElement.rowIndex : "";
      const plyCnt = S.currentGame && Array.isArray(S.currentGame.moves) ? S.currentGame.moves.length : "";
      const gid = S.currentGame ? S.currentGame.game_id : "";
      const key = `${gid}|${rowIdx}|${el.textContent}|${plyCnt}`;
      if (window._mcScrollKey === key) return;
      window._mcScrollKey = key;
      const er = el.getBoundingClientRect();
      const br = box.getBoundingClientRect();
      if (er.top < br.top) box.scrollTop -= (br.top - er.top) + 4;
      else if (er.bottom > br.bottom) box.scrollTop += (er.bottom - br.bottom) + 4;
      return;
    }
    box = box.parentElement;
  }
}
function fmtErr(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map(e => {
      const loc = Array.isArray(e?.loc) ? e.loc.filter(x => x !== "body").join(".") : "";
      const m = e?.msg || JSON.stringify(e);
      return loc ? `${loc}: ${m}` : m;
    }).join(" | ") || fallback;
  }
  try { return JSON.stringify(detail); } catch (_) { return fallback; }
}
function setPlayFeedback(msg, isErr = false) {
  const el = $("play-fb");
  el.textContent = fmtErr(msg, "");
  el.className = "feedback" + (isErr ? " err" : "");
}
function setAuthFeedback(msg, isErr = false) {
  const el = $("auth-fb");
  el.textContent = msg;
  el.className = "feedback" + (isErr ? " err" : "");
}
function setMeFeedback(msg, isErr = false) {
  const el = $("me-fb");
  el.textContent = msg;
  el.className = "feedback" + (isErr ? " err" : "");
}

function selectedTargetIdentity() {
  if (S.user) {
    const sel = $("play-target-select").value || "web";
    if (sel === "web") return { board_id: S.user.user_key, player_name: S.user.display_name, isCustom: false };
    if (sel === "custom") {
      const cb = $("play-custom-bid").value.trim();
      return { board_id: cb, player_name: null, isCustom: true };
    }
    return { board_id: sel, player_name: S.user.display_name, isCustom: false };
  }
  return {
    board_id: $("bid").value.trim(),
    player_name: $("pname").value.trim() || null,
    isCustom: false,
  };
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
function getAnnotColor(e) {
  if (e.ctrlKey || e.metaKey) return "red";
  if (e.shiftKey) return "green";
  if (e.altKey) return "blue";
  return "orange";
}
function sqToVisCenter(sq) {
  const c = FILES.indexOf(sq[0]);
  const r = 8 - Number(sq[1]);
  const vr = S.flipped ? 7 - r : r;
  const vc = S.flipped ? 7 - c : c;
  return { x: vc * 100 + 50, y: vr * 100 + 50 };
}
function clearAnnotations() {
  if (S.arrows.size === 0 && S.highlights.size === 0) return;
  S.arrows.clear();
  S.highlights.clear();
  renderArrows();
  renderBoard();
}

function getViewedState() {
  const g = S.currentGame;
  if (!g) return { fen: START_FEN, lastMove: "", inCheck: false, totalPlies: 0, ply: 0, turn: "white" };
  const moves = Array.isArray(g.moves) ? g.moves : [];
  const fens = Array.isArray(g.fens) && g.fens.length === moves.length + 1 ? g.fens : null;
  const totalPlies = moves.length;
  const ply = fens ? Math.max(0, Math.min(S.viewPly, totalPlies)) : totalPlies;
  const fen = fens ? fens[ply] : (g.fen || START_FEN);
  const turn = fen.split(" ")[1] === "b" ? "black" : "white";
  const lastMove = ply > 0 ? moves[ply - 1] : "";
  let inCheck = false;
  if (ply === totalPlies) inCheck = Boolean(g.in_check);
  else if (ply > 0 && Array.isArray(g.san_moves) && g.san_moves[ply - 1]) {
    const sm = g.san_moves[ply - 1];
    inCheck = sm.endsWith("+") || sm.endsWith("#");
  }
  return { fen, lastMove, inCheck, totalPlies, ply, turn };
}

function myRoleInGame(g) {
  if (!g) return null;
  if (S.user) {
    const linked = Array.isArray(S.user.linked_boards) ? S.user.linked_boards : [];
    if (g.white_account_id === S.user.user_key || g.white_board_id === S.user.user_key || linked.includes(g.white_board_id)) return "white";
    if (g.black_account_id === S.user.user_key || g.black_board_id === S.user.user_key || linked.includes(g.black_board_id)) return "black";
  }
  if (S.guestBoardId) {
    if (g.white_board_id === S.guestBoardId && !g.white_board_id.startsWith("web:")) return "white";
    if (g.black_board_id === S.guestBoardId && !g.black_board_id.startsWith("web:")) return "black";
  }
  return null;
}
function mySeatBoardId(g) {
  const role = myRoleInGame(g);
  if (!role || !g) return null;
  return role === "white" ? g.white_board_id : g.black_board_id;
}

function interactionMode() {
  const g = S.currentGame;
  if (!g || g.status !== "active" || S.sendingMove) return "none";
  const st = getViewedState();
  if (st.ply !== st.totalPlies) return "none";
  const role = myRoleInGame(g);
  if (!role) return "none";
  if (role === st.turn) return "move";
  return S.premoveEnabled ? "premove" : "none";
}

function isPieceOfColor(piece, color) {
  if (!piece) return false;
  return color === "white" ? piece === piece.toUpperCase() : piece === piece.toLowerCase();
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

function premoveTargetsFor(sq, fen, role) {
  const out = new Set();
  if (!sq || !fen || !role) return out;
  const rows = parseFen(fen);
  const c0 = FILES.indexOf(sq[0]);
  const r0 = 8 - Number(sq[1]);
  if (r0 < 0 || r0 > 7 || c0 < 0 || c0 > 7) return out;
  const piece = rows[r0][c0];
  if (!isPieceOfColor(piece, role)) return out;
  const t = piece.toLowerCase();
  const castling = (fen.split(" ")[2] || "-");
  const add = (r, c) => {
    if (r >= 0 && r <= 7 && c >= 0 && c <= 7 && !(r === r0 && c === c0)) out.add(FILES[c] + (8 - r));
  };
  if (t === "p") {
    const dir = role === "white" ? -1 : 1;
    add(r0 + dir, c0);
    add(r0 + dir, c0 - 1);
    add(r0 + dir, c0 + 1);
    if ((role === "white" && r0 === 6) || (role === "black" && r0 === 1)) add(r0 + 2 * dir, c0);
  } else if (t === "n") {
    [[-2,-1],[-2,1],[-1,-2],[-1,2],[1,-2],[1,2],[2,-1],[2,1]].forEach(([dr, dc]) => add(r0 + dr, c0 + dc));
  } else if (t === "b" || t === "r" || t === "q") {
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        if (r === r0 && c === c0) continue;
        const dr = Math.abs(r - r0), dc = Math.abs(c - c0);
        if ((t === "b" || t === "q") && dr === dc) add(r, c);
        if ((t === "r" || t === "q") && (dr === 0 || dc === 0)) add(r, c);
      }
    }
  } else if (t === "k") {
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) add(r0 + dr, c0 + dc);
    if (role === "white" && sq === "e1") {
      if (castling.includes("K")) out.add("g1");
      if (castling.includes("Q")) out.add("c1");
    } else if (role === "black" && sq === "e8") {
      if (castling.includes("k")) out.add("g8");
      if (castling.includes("q")) out.add("c8");
    }
  }
  return out;
}

function activeTargetsFor(sq) {
  const mode = interactionMode();
  if (mode === "move") return legalTargetsFor(sq);
  if (mode === "premove") return premoveTargetsFor(sq, getViewedState().fen, myRoleInGame(S.currentGame));
  return new Set();
}

// ---------- Arrows SVG ----------

function buildArrowMarkup(fromSq, toSq, strokeColor, opacity = 0.86, width = 18) {
  const p1 = sqToVisCenter(fromSq);
  const p2 = sqToVisCenter(toSq);
  const dx = p2.x - p1.x, dy = p2.y - p1.y;
  const adx = Math.abs(dx), ady = Math.abs(dy);
  const isKnight = (adx === 100 && ady === 200) || (adx === 200 && ady === 100);
  const headLen = width * 2.05, headHalf = width * 1.25;

  if (isKnight) {
    const mid = adx > ady ? { x: p2.x, y: p1.y } : { x: p1.x, y: p2.y };
    const sx = Math.sign(mid.x - p1.x), sy = Math.sign(mid.y - p1.y);
    const ux = Math.sign(p2.x - mid.x), uy = Math.sign(p2.y - mid.y);
    const startX = p1.x + sx * 18, startY = p1.y + sy * 18;
    const tipX = p2.x - ux * 8, tipY = p2.y - uy * 8;
    const baseX = tipX - ux * headLen, baseY = tipY - uy * headLen;
    const px = -uy, py = ux;
    const pts = `${tipX},${tipY} ${baseX + px * headHalf},${baseY + py * headHalf} ${baseX - px * headHalf},${baseY - py * headHalf}`;
    return `<g opacity="${opacity}"><path d="M${startX},${startY} L${mid.x},${mid.y} L${baseX},${baseY}" fill="none" stroke="${strokeColor}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="butt"/><polygon points="${pts}" fill="${strokeColor}"/></g>`;
  }

  const len = Math.hypot(dx, dy);
  if (len < 10) return "";
  const ux = dx / len, uy = dy / len;
  const startX = p1.x + ux * 20, startY = p1.y + uy * 20;
  const tipX = p2.x - ux * 8, tipY = p2.y - uy * 8;
  const baseX = tipX - ux * headLen, baseY = tipY - uy * headLen;
  const px = -uy, py = ux;
  const pts = `${tipX},${tipY} ${baseX + px * headHalf},${baseY + py * headHalf} ${baseX - px * headHalf},${baseY - py * headHalf}`;
  return `<g opacity="${opacity}"><line x1="${startX}" y1="${startY}" x2="${baseX}" y2="${baseY}" stroke="${strokeColor}" stroke-width="${width}" stroke-linecap="butt"/><polygon points="${pts}" fill="${strokeColor}"/></g>`;
}

function renderArrows() {
  let out = "";
  const g = S.currentGame;
  const st = getViewedState();
  if (S.premove && g && S.premove.gameId === g.game_id && g.status === "active" && st.ply === st.totalPlies) {
    out += buildArrowMarkup(S.premove.from, S.premove.to, "#f43f5e", 0.5, 13);
  }
  for (const arr of S.arrows.values()) {
    const col = (ANNOT_COLORS[arr.color] || ANNOT_COLORS.orange).stroke;
    out += buildArrowMarkup(arr.from, arr.to, col, 0.86, 18);
  }
  if (S.rightDrag && S.rightDrag.hoverSq && S.rightDrag.hoverSq !== S.rightDrag.startSq) {
    const col = (ANNOT_COLORS[S.rightDrag.color] || ANNOT_COLORS.orange).stroke;
    out += buildArrowMarkup(S.rightDrag.startSq, S.rightDrag.hoverSq, col, 0.55, 18);
  }
  $("arrows-svg").innerHTML = out;
}

function renderPromo() {
  const overlay = $("promo-overlay");
  if (!S.pendingPromo) { overlay.style.display = "none"; return; }
  const isW = S.pendingPromo.color === "white";
  $("promo-title").textContent = S.pendingPromo.isPremove ? "Coronación (Premove)" : "Elige pieza de coronación";
  const labels = { q: "Dama", r: "Torre", b: "Alfil", n: "Caballo" };
  $("promo-choices").innerHTML = ["q", "r", "b", "n"].map(p => {
    const uci = `${S.pendingPromo.from}${S.pendingPromo.to}${p}`;
    const ch = isW ? p.toUpperCase() : p;
    return `<button class="promo-btn" data-uci="${uci}" title="${labels[p]}" aria-label="${labels[p]}">${SVG_CACHE[ch]}</button>`;
  }).join("");
  overlay.style.display = "flex";
}

function formatNameBar(name, elo, delta, isBot) {
  let html = `<span>${esc(name)}</span>`;
  if (isBot) html += `<span class="badge bot">BOT</span>`;
  if (typeof elo === "number") html += `<span class="elo-chip">${elo}</span>`;
  if (typeof delta === "number" && delta !== 0) {
    html += `<span class="elo-delta ${delta > 0 ? "pos" : "neg"}">${delta > 0 ? "+" : ""}${delta}</span>`;
  }
  return html;
}

function renderPlayPanel() {
  $("play-target-logged").style.display = S.user ? "flex" : "none";
  $("play-target-guest").style.display = S.user ? "none" : "flex";

  if (S.user) {
    const linked = Array.isArray(S.user.linked_boards) ? S.user.linked_boards : [];
    const targetKey = `${S.user.user_key}|${linked.join(",")}`;
    if (targetKey !== S.lastTargetKey) {
      S.lastTargetKey = targetKey;
      const prev = $("play-target-select").value;
      let opts = `<option value="web">Navegador (@${esc(S.user.username)})</option>`;
      for (const b of linked) opts += `<option value="${esc(b)}">Tablero ESP32: ${esc(b)}</option>`;
      opts += `<option value="custom">Otro board_id (ESP32 sin vincular)</option>`;
      $("play-target-select").innerHTML = opts;
      if (prev && [...$("play-target-select").options].some(o => o.value === prev)) {
        $("play-target-select").value = prev;
      }
      $("play-custom-bid").style.display = $("play-target-select").value === "custom" ? "block" : "none";
    }
  } else {
    S.lastTargetKey = "";
  }

  // Bot catalog cards
  const bots = S.botCatalog || [];
  if (bots.length && !bots.some(b => b.id === S.selectedBotId)) {
    S.selectedBotId = S.stockfishAvailable && bots.some(b => b.id === "sf_1000") ? "sf_1000" : "medium";
  }
  const bKey = `${S.stockfishAvailable}|${S.selectedBotId}|${bots.map(b => b.id + ":" + b.effective_engine).join(",")}`;
  if (bKey !== S.lastBotsKey) {
    S.lastBotsKey = bKey;
    if (!bots.length) {
      $("bot-grid").innerHTML = `<div class="empty-note" style="grid-column:1/-1">Cargando bots...</div>`;
    } else {
      $("bot-grid").innerHTML = bots.map(b => {
        const sel = b.id === S.selectedBotId ? " selected" : "";
        return `<button type="button" class="bot-card${sel}" data-bot-id="${esc(b.id)}">
          <div class="bot-card-top">
            <span class="bot-card-name">${esc(b.name)}</span>
            <span class="bot-card-elo">${b.elo}</span>
          </div>
          <span class="bot-card-sub">${esc(b.desc)}</span>
        </button>`;
      }).join("");
    }
  }

  const selBot = bots.find(b => b.id === S.selectedBotId);
  $("btn-play-bot").textContent = selBot ? `¡Jugar contra ${selBot.name}!` : "¡Jugar contra Bot!";

  document.querySelectorAll(".color-btn").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.color === S.botColor);
  });

  $("play-engine-chip").textContent = S.stockfishAvailable ? "Stockfish ON" : "Motor Python";
  $("play-engine-chip").className = S.stockfishAvailable ? "badge live" : "badge search";

  // Queue state for human tab
  const ident = selectedTargetIdentity();
  const myBoard = ident.board_id ? S.boards.find(b => b.board_id === ident.board_id) : null;
  const searching = myBoard && myBoard.status === "searching";
  const inGame = myBoard && myBoard.status === "in_game" && S.games.some(g => g.status === "active" && g.game_id === myBoard.game_id);
  $("btn-leave").style.display = searching ? "inline-block" : "none";
  $("btn-join").textContent = inGame ? "Ir a partida activa" : (searching ? "En cola..." : "Buscar rival");
}

function renderBoard() {
  const g = S.currentGame;
  const st = getViewedState();
  const role = myRoleInGame(g);
  const mode = interactionMode();

  if (mode === "none" && (S.selectedSq || S.pendingPromo)) {
    S.selectedSq = null;
    S.pendingPromo = null;
    renderPromo();
  }

  const targets = mode !== "none" && S.selectedSq ? activeTargetsFor(S.selectedSq) : new Set();
  const targetStr = [...targets].sort().join(",");
  const hlEntries = [...S.highlights.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([k, v]) => `${k}:${v}`).join(",");
  const pmKey = S.premove && g && S.premove.gameId === g.game_id ? S.premove.uci : "";
  const dragOrigin = S.leftDrag && S.leftDrag.dragging ? S.leftDrag.startSq : "";
  const key = `${st.fen}|${st.lastMove}|${st.inCheck}|${S.flipped}|${st.turn}|${mode}|${S.selectedSq || ""}|${targetStr}|${hlEntries}|${pmKey}|${dragOrigin}`;

  if (key !== S.lastBoardKey) {
    S.lastBoardKey = key;
    const rows = parseFen(st.fen);
    const hlFrom = st.lastMove ? st.lastMove.slice(0, 2) : "";
    const hlTo = st.lastMove ? st.lastMove.slice(2, 4) : "";
    const checkKing = st.inCheck ? (st.turn === "white" ? "K" : "k") : "";
    const showPm = S.premove && g && S.premove.gameId === g.game_id && g.status === "active" && st.ply === st.totalPlies;

    let html = "";
    for (let vr = 0; vr < 8; vr++) {
      for (let vc = 0; vc < 8; vc++) {
        const r = S.flipped ? 7 - vr : vr;
        const c = S.flipped ? 7 - vc : vc;
        const sqName = FILES[c] + (8 - r);
        const piece = rows[r][c];
        const cls = ["sq", (r + c) % 2 === 0 ? "light" : "dark"];
        if (sqName === hlFrom || sqName === hlTo) cls.push("hl");
        if (showPm && (sqName === S.premove.from || sqName === S.premove.to)) cls.push("premove");
        const annot = S.highlights.get(sqName);
        if (annot && ANNOT_COLORS[annot]) cls.push(ANNOT_COLORS[annot].cls);
        if (checkKing && piece === checkKing) cls.push("in-check");
        if (S.selectedSq === sqName) {
          cls.push("selected");
          if (mode === "premove") cls.push("pm-sel");
        }
        const isTarget = targets.has(sqName);
        if (isTarget) {
          cls.push("target");
          if (mode === "premove") cls.push("pm-dot");
          const isEnPassant = st.fen.split(" ")[3] === sqName && S.selectedSq && (rows[8 - Number(S.selectedSq[1])][FILES.indexOf(S.selectedSq[0])] || "").toLowerCase() === "p";
          if ((piece && !isPieceOfColor(piece, role)) || isEnPassant) cls.push("capture");
        }
        const isMinePiece = mode !== "none" && role && isPieceOfColor(piece, role);
        if (isMinePiece || isTarget) cls.push("playable");
        if (dragOrigin === sqName) cls.push("dragging-origin");
        const rCoord = vc === 0 ? `<span class="coord-r">${8 - r}</span>` : "";
        const fCoord = vr === 7 ? `<span class="coord-f">${FILES[c]}</span>` : "";
        const svg = piece && SVG_CACHE[piece] ? SVG_CACHE[piece] : "";
        html += `<div class="${cls.join(" ")}" data-sq="${sqName}" data-piece="${piece}">${rCoord}${fCoord}${svg}</div>`;
      }
    }
    $("board").innerHTML = html;
  }

  renderArrows();
  $("empty-banner").style.display = g ? "none" : "flex";
  const hint = $("play-hint");

  if (!g) {
    $("game-badge").innerHTML = `<span class="badge off">Sin partida</span>`;
    $("game-meta").textContent = "—";
    $("top-name").textContent = "Negras"; $("top-id").textContent = "—";
    $("bot-name").textContent = "Blancas"; $("bot-id").textContent = "—";
    $("top-turn").style.display = "none"; $("bot-turn").style.display = "none";
    $("btn-resign").style.display = "none";
    $("btn-draw").style.display = "none";
    hint.className = "play-hint";
    hint.innerHTML = `<span>Elige un bot o busca rival en <strong>Jugar ahora</strong>.</span>`;
  } else {
    const isActive = g.status === "active";
    if (isActive) {
      $("game-badge").innerHTML = `<span class="badge live"><span class="dot ok pulse"></span>EN VIVO</span>`;
    } else {
      const resTxt = g.result ? ` ${esc(g.result)}` : "";
      const why = g.result_reason ? ` · ${esc(g.result_reason)}` : "";
      $("game-badge").innerHTML = `<span class="badge fin">FINALIZADA${resTxt}${why}</span>`;
    }
    $("game-meta").textContent = `${g.game_id} · ${st.totalPlies} jug.${g.rated ? " · Elo" : ""}`;

    const topIsWhite = S.flipped;
    $("top-swatch").className = "color-swatch " + (topIsWhite ? "w" : "b");
    $("top-name").innerHTML = topIsWhite
      ? formatNameBar(g.white_name, g.white_elo_before, g.white_elo_delta, g.white_is_bot)
      : formatNameBar(g.black_name, g.black_elo_before, g.black_elo_delta, g.black_is_bot);
    $("top-id").textContent = topIsWhite ? g.white_board_id : g.black_board_id;

    $("bot-swatch").className = "color-swatch " + (topIsWhite ? "b" : "w");
    $("bot-name").innerHTML = topIsWhite
      ? formatNameBar(g.black_name, g.black_elo_before, g.black_elo_delta, g.black_is_bot)
      : formatNameBar(g.white_name, g.white_elo_before, g.white_elo_delta, g.white_is_bot);
    $("bot-id").textContent = topIsWhite ? g.black_board_id : g.white_board_id;

    const showTurn = isActive || st.ply < st.totalPlies;
    const topHasTurn = showTurn && (topIsWhite ? st.turn === "white" : st.turn === "black");
    const botHasTurn = showTurn && !topHasTurn;
    const topIsMine = role && (topIsWhite ? role === "white" : role === "black");
    const botIsMine = role && !topIsMine;

    $("top-turn").style.display = topHasTurn ? "inline-flex" : "none";
    $("bot-turn").style.display = botHasTurn ? "inline-flex" : "none";
    $("top-turn").textContent = st.inCheck ? "JAQUE" : (topIsMine ? "Tu turno" : "Pensando");
    $("bot-turn").textContent = st.inCheck ? "JAQUE" : (botIsMine ? "Tu turno" : "Pensando");
    $("top-turn").className = "turn-chip" + (st.inCheck ? " check" : (topIsMine ? " mine" : ""));
    $("bot-turn").className = "turn-chip" + (st.inCheck ? " check" : (botIsMine ? " mine" : ""));

    const seatBid = mySeatBoardId(g);
    const canAct = isActive && Boolean(role);
    const drawOfferBy = g.draw_offer_by || null;
    const drawOfferedByOpp = canAct && Boolean(drawOfferBy) && drawOfferBy !== seatBid;
    const drawOfferedByMe = canAct && drawOfferBy === seatBid;

    $("btn-resign").style.display = canAct ? "inline-block" : "none";
    $("btn-resign").textContent = st.totalPlies < 2 ? "Abortar" : "Rendirse";

    const showDrawBtn = canAct && st.totalPlies >= 2 && !drawOfferedByOpp;
    $("btn-draw").style.display = showDrawBtn ? "inline-block" : "none";
    $("btn-draw").textContent = drawOfferedByMe ? "Cancelar tablas" : "Tablas";

    if (!isActive) {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Partida finalizada (${esc(g.result || "—")})${g.result_reason ? ` · ${esc(g.result_reason)}` : ""}.</span>`;
    } else if (st.ply < st.totalPlies) {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Viendo historial (${st.ply}/${st.totalPlies}). Pulsa <strong>En directo</strong> para volver.</span>`;
    } else if (drawOfferedByOpp) {
      hint.className = "play-hint my-turn";
      hint.innerHTML = `<span>Tu rival ofrece tablas${role === st.turn ? " (es tu turno)" : ""}.</span><span class="btn-row"><button id="btn-accept-draw" class="primary" style="padding:2px 8px;font-size:0.72rem">Aceptar</button><button id="btn-decline-draw" style="padding:2px 8px;font-size:0.72rem">Rechazar</button></span>`;
    } else if (role === st.turn) {
      hint.className = "play-hint my-turn";
      hint.innerHTML = `<span>Tu turno (${role === "white" ? "blancas" : "negras"}): clic o arrastra una pieza.</span>`;
    } else if (role && S.premove && S.premove.gameId === g.game_id) {
      hint.className = "play-hint premove-set";
      hint.innerHTML = `<span>Premove: <code>${esc(S.premove.from)} → ${esc(S.premove.to)}${S.premove.uci[4] ? "=" + S.premove.uci[4].toUpperCase() : ""}</code></span><button id="btn-cancel-pm" style="padding:2px 8px;font-size:0.72rem">Cancelar</button>`;
    } else if (role) {
      const opp = role === "white" ? g.black_name : g.white_name;
      hint.className = "play-hint";
      hint.innerHTML = `<span>Esperando a <strong>${esc(opp)}</strong>${S.premoveEnabled ? " · puedes dejar premove." : "..."}</span>`;
    } else {
      hint.className = "play-hint";
      hint.innerHTML = `<span>Modo espectador · clic derecho para flechas y casillas.</span>`;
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
  if (active) scrollMoveIntoBox(active);
}

function renderAuth() {
  const outEl = $("auth-logged-out");
  const inEl = $("auth-logged-in");
  const chip = $("auth-status-chip");
  if (!S.user) {
    outEl.style.display = "block";
    inEl.style.display = "none";
    chip.className = "badge off";
    chip.textContent = "Sin sesión";
    renderPlayPanel();
    return;
  }
  outEl.style.display = "none";
  inEl.style.display = "flex";
  chip.className = "badge live";
  chip.textContent = "Conectado";
  $("me-name").textContent = S.user.display_name;
  $("me-handle").textContent = `@${S.user.username} · ${S.user.user_key}`;
  $("me-elo").textContent = `${S.user.elo} Elo`;
  $("me-stats").textContent = `${S.user.wins}V · ${S.user.draws}E · ${S.user.losses}D · Máx ${S.user.peak_elo}`;

  const linked = S.user.linked_boards || [];
  $("linked-boards-list").innerHTML = linked.length
    ? linked.map(b => `<span class="board-chip">${esc(b)}<button data-unlink="${esc(b)}" title="Desvincular">×</button></span>`).join("")
    : `<span class="player-id">Ningún tablero físico vinculado.</span>`;

  renderPlayPanel();
}

function renderLeaderboard() {
  const players = S.leaderboard.players || [];
  const bots = S.leaderboard.bots || [];
  if (!players.length) {
    $("lb-wrap").innerHTML = `<div class="empty-note">Sin jugadores registrados aún.</div>`;
  } else {
    $("lb-wrap").innerHTML = `<table class="lb-table">
      <thead><tr><th>#</th><th>Jugador</th><th class="num">Elo</th><th class="num">V/E/D</th></tr></thead>
      <tbody>${players.map((p, idx) => {
        const isMe = S.user && S.user.user_key === p.user_key;
        const tag = p.auth_type === "web"
          ? `<span class="badge online" style="padding:0 5px;font-size:0.62rem">WEB</span>`
          : `<span class="badge off" style="padding:0 5px;font-size:0.62rem">ESP</span>`;
        return `<tr class="${isMe ? "lb-me" : ""}">
          <td class="lb-rank">${idx + 1}</td>
          <td>${esc(p.display_name)} ${tag}</td>
          <td class="num"><strong>${p.elo}</strong></td>
          <td class="num" style="color:var(--muted)">${p.wins}/${p.draws}/${p.losses}</td>
        </tr>`;
      }).join("")}</tbody>
    </table>`;
  }
  if (bots.length) {
    $("lb-bots-wrap").style.display = "block";
    $("lb-bots-summary").textContent = `Bots de referencia (${bots.length})`;
    $("lb-bots").innerHTML = `<table class="lb-table">
      <tbody>${bots.map(b => `<tr>
        <td>${esc(b.display_name)} <span class="badge bot" style="padding:0 5px;font-size:0.62rem">BOT</span></td>
        <td class="num"><strong>${b.elo}</strong></td>
        <td class="num" style="color:var(--muted)">${b.wins}/${b.draws}/${b.losses}</td>
      </tr>`).join("")}</tbody>
    </table>`;
  } else {
    $("lb-bots-wrap").style.display = "none";
  }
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
      const wd = typeof g.white_elo_delta === "number" && g.white_elo_delta !== 0 ? ` (${g.white_elo_delta > 0 ? "+" : ""}${g.white_elo_delta})` : "";
      const bd = typeof g.black_elo_delta === "number" && g.black_elo_delta !== 0 ? ` (${g.black_elo_delta > 0 ? "+" : ""}${g.black_elo_delta})` : "";
      return `<div class="match-item${sel}" data-game-id="${esc(g.game_id)}">
        <div class="match-top">
          <span class="match-names">${esc(g.white_name)}${wd} vs ${esc(g.black_name)}${bd}</span>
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

  renderAuth();
}

// ---------- API Sync ----------

async function loadMe() {
  if (!S.token) { S.user = null; renderAuth(); return; }
  try {
    const r = await fetch("/api/auth/me", { headers: authHeaders() });
    if (r.ok) { const d = await r.json(); S.user = d.user; }
    else if (r.status === 401) { S.token = ""; S.user = null; savePref("mc_auth_token", ""); }
  } catch (_) {}
  renderAuth();
}

async function fetchGameDetail(forceLive = false) {
  if (!S.selectedGameId) {
    S.currentGame = null;
    renderBoard(); renderMoves();
    return;
  }
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(S.selectedGameId));
    if (!r.ok) {
      S.currentGame = null;
      renderBoard(); renderMoves();
      return;
    }
    const g = await r.json();
    const newLen = Array.isArray(g.moves) ? g.moves.length : 0;
    const prevSeen = S.lastGameLenSeen[g.game_id];
    const gameAdvanced = typeof prevSeen === "number" && newLen > prevSeen;
    S.lastGameLenSeen[g.game_id] = newLen;
    S.currentGame = g;

    if (gameAdvanced && S.liveMode) { S.arrows.clear(); S.highlights.clear(); }
    if (g.status !== "active" && S.premove && S.premove.gameId === g.game_id) S.premove = null;

    if (S.autoFlippedGameId !== g.game_id) {
      const role = myRoleInGame(g);
      if (role) { S.flipped = (role === "black"); S.autoFlippedGameId = g.game_id; }
    }

    if (forceLive || S.liveMode || typeof prevSeen !== "number") {
      S.viewPly = newLen;
      if (forceLive) S.liveMode = true;
    }
    renderBoard();
    renderMoves();

    if (S.premove && S.premove.gameId === g.game_id && g.status === "active" && !S.sendingMove) {
      const role = myRoleInGame(g);
      if (role && role === g.turn) {
        const pm = S.premove;
        S.premove = null;
        const legal = Array.isArray(g.legal_moves) ? g.legal_moves : [];
        if (legal.includes(pm.uci)) await submitMove(pm.uci, true);
        else { toast("Premove cancelado (ya no es legal)"); renderBoard(); }
      }
    }
  } catch (_) {}
}

async function submitMove(uci, isPremove = false) {
  const g = S.currentGame;
  const seatBid = mySeatBoardId(g);
  if (!g || !seatBid || S.sendingMove) return;
  S.sendingMove = true;
  S.pendingPromo = null;
  renderPromo();
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(g.game_id) + "/move", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: seatBid, uci }),
    });
    const d = await r.json();
    if (!r.ok) { toast(fmtErr(d.detail, "No se pudo realizar la jugada")); return; }
    S.selectedSq = null;
    S.arrows.clear();
    S.highlights.clear();
    S.currentGame = d;
    S.lastGameLenSeen[d.game_id] = Array.isArray(d.moves) ? d.moves.length : 0;
    S.viewPly = S.lastGameLenSeen[d.game_id];
    S.liveMode = true;
    renderBoard();
    renderMoves();
    if (isPremove) toast("Premove jugado");
    if (d.status === "finished") setTimeout(refreshAll, 250);
  } catch (_) {
    toast("Error de red al enviar la jugada");
  } finally {
    S.sendingMove = false;
    renderBoard();
  }
}

async function refreshAll() {
  try {
    const reqs = [fetch("/api/health"), fetch("/api/lobby"), fetch("/api/leaderboard")];
    if (S.token) reqs.push(fetch("/api/auth/me", { headers: authHeaders() }));
    const [hr, lr, lbr, mer] = await Promise.all(reqs);

    if (hr.ok) {
      const h = await hr.json();
      $("mqtt-dot").className = "dot " + (h.mqtt_connected ? "ok" : "err");
      $("mqtt-text").textContent = h.mqtt_connected ? `MQTT TLS · ${h.mqtt_port || 8883}` : "MQTT desconectado";
      S.stockfishAvailable = Boolean(h.stockfish_available);
      $("sf-dot").className = "dot " + (S.stockfishAvailable ? "ok" : "warn");
      $("sf-text").textContent = S.stockfishAvailable ? "Stockfish ON" : "Solo Python";
      $("kpi-boards").textContent = h.boards_count ?? 0;
      $("kpi-queue").textContent = h.queue_size ?? 0;
      $("kpi-active").textContent = h.active_games ?? 0;
    }
    if (mer && mer.ok) { const md = await mer.json(); S.user = md.user; }
    else if (mer && mer.status === 401) { S.token = ""; S.user = null; savePref("mc_auth_token", ""); }

    if (lbr.ok) { S.leaderboard = await lbr.json(); renderLeaderboard(); }

    if (lr.ok) {
      const l = await lr.json();
      S.boards = Array.isArray(l.boards) ? l.boards : [];
      S.games = Array.isArray(l.games) ? l.games : [];
      S.serverTime = l.server_time || Math.floor(Date.now() / 1000);
      if (l.bots && Array.isArray(l.bots.bots)) {
        S.stockfishAvailable = Boolean(l.bots.stockfish_available);
        S.botCatalog = l.bots.bots;
      }

      const exists = S.selectedGameId && S.games.some(g => g.game_id === S.selectedGameId);
      if (!S.selectedGameId || (!exists && !S.currentGame)) {
        const myActive = S.games.find(g => g.status === "active" && myRoleInGame(g));
        const firstActive = S.games.find(g => g.status === "active");
        const pick = myActive || firstActive || S.games[0] || null;
        if (pick) selectGame(pick.game_id, false);
      }
      renderLobby();
    }
    S.lastLobbySync = Date.now();
  } catch (_) {
    $("mqtt-dot").className = "dot err";
    $("mqtt-text").textContent = "Sin conexión";
  }
  await fetchGameDetail(false);
}

async function pollTick() {
  if (S.pollBusy) return;
  S.pollBusy = true;
  try {
    const now = Date.now();
    if (now - S.lastLobbySync >= 2500) await refreshAll();
    else if (S.currentGame && S.currentGame.status === "active") await fetchGameDetail(false);
  } finally {
    S.pollBusy = false;
  }
}

function selectGame(gid, pushUrl = true) {
  if (S.selectedGameId !== gid) {
    S.premove = null;
    S.arrows.clear();
    S.highlights.clear();
    S.selectedSq = null;
    S.pendingPromo = null;
    renderPromo();
  }
  S.selectedGameId = gid;
  S.liveMode = true;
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
  S.arrows.clear();
  S.highlights.clear();
  renderPromo();
  renderBoard();
  renderMoves();
}

function isPawnPromoSquare(fromSq, toSq, fen, role) {
  const rows = parseFen(fen);
  const piece = rows[8 - Number(fromSq[1])][FILES.indexOf(fromSq[0])];
  if (!piece || piece.toLowerCase() !== "p") return false;
  return (role === "white" && toSq[1] === "8") || (role === "black" && toSq[1] === "1");
}

function attemptMoveOrPremove(fromSq, toSq) {
  const g = S.currentGame;
  const mode = interactionMode();
  if (!g || mode === "none" || fromSq === toSq) return false;
  const st = getViewedState();
  const role = myRoleInGame(g);

  if (mode === "move") {
    const legal = Array.isArray(g.legal_moves) ? g.legal_moves : [];
    const matches = legal.filter(m => m.slice(0, 2) === fromSq && m.slice(2, 4) === toSq);
    if (matches.length === 1) { submitMove(matches[0], false); return true; }
    if (matches.length > 1) {
      S.pendingPromo = { from: fromSq, to: toSq, color: role, isPremove: false };
      renderPromo();
      return true;
    }
    return false;
  }

  if (mode === "premove") {
    const targets = premoveTargetsFor(fromSq, st.fen, role);
    if (!targets.has(toSq)) return false;
    if (isPawnPromoSquare(fromSq, toSq, st.fen, role)) {
      S.pendingPromo = { from: fromSq, to: toSq, color: role, isPremove: true };
      renderPromo();
      return true;
    }
    S.premove = { gameId: g.game_id, uci: fromSq + toSq, from: fromSq, to: toSq };
    S.selectedSq = null;
    renderBoard();
    return true;
  }
  return false;
}

// ---------- Mouse & Board Events ----------

const boardEl = $("board");
const ghostEl = $("drag-ghost");

boardEl.addEventListener("contextmenu", e => e.preventDefault());
$("board-frame").addEventListener("contextmenu", e => e.preventDefault());

boardEl.addEventListener("mousedown", e => {
  const sqEl = e.target.closest(".sq");
  if (!sqEl || S.pendingPromo) return;
  const sq = sqEl.dataset.sq;
  const piece = sqEl.dataset.piece || "";

  if (e.button === 2) {
    e.preventDefault();
    S.rightDrag = { startSq: sq, hoverSq: sq, color: getAnnotColor(e), plain: !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey };
    renderArrows();
    return;
  }

  if (e.button === 0) {
    e.preventDefault();
    clearAnnotations();
    const mode = interactionMode();
    if (mode === "none") return;
    const role = myRoleInGame(S.currentGame);
    const isMine = role && isPieceOfColor(piece, role);

    if (S.selectedSq && S.selectedSq !== sq && !isMine) {
      if (attemptMoveOrPremove(S.selectedSq, sq)) return;
      S.selectedSq = null;
      renderBoard();
      return;
    }

    if (isMine) {
      S.leftDrag = {
        startSq: sq, piece,
        startX: e.clientX, startY: e.clientY,
        dragging: false, wasAlreadySelected: S.selectedSq === sq,
      };
      S.selectedSq = sq;
      renderBoard();
    } else {
      S.selectedSq = null;
      renderBoard();
    }
  }
});

window.addEventListener("mousemove", e => {
  if (S.rightDrag) {
    const el = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".sq");
    if (el && el.dataset.sq !== S.rightDrag.hoverSq) {
      S.rightDrag.hoverSq = el.dataset.sq;
      renderArrows();
    }
  }
  if (S.leftDrag) {
    const dist = Math.hypot(e.clientX - S.leftDrag.startX, e.clientY - S.leftDrag.startY);
    if (!S.leftDrag.dragging && dist > 6) {
      S.leftDrag.dragging = true;
      ghostEl.innerHTML = SVG_CACHE[S.leftDrag.piece] || "";
      ghostEl.style.display = "block";
      renderBoard();
    }
    if (S.leftDrag.dragging) {
      ghostEl.style.left = e.clientX + "px";
      ghostEl.style.top = e.clientY + "px";
    }
  }
});

window.addEventListener("mouseup", e => {
  if (S.rightDrag && e.button === 2) {
    const rd = S.rightDrag;
    S.rightDrag = null;
    const el = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".sq");
    const endSq = el ? el.dataset.sq : rd.hoverSq;

    if (endSq === rd.startSq) {
      if (rd.plain && S.premove) {
        S.premove = null;
        toast("Premove cancelado");
        renderBoard();
        return;
      }
      if (S.highlights.get(endSq) === rd.color) S.highlights.delete(endSq);
      else S.highlights.set(endSq, rd.color);
      renderBoard();
    } else if (endSq) {
      const akey = `${rd.startSq}>${endSq}`;
      const existing = S.arrows.get(akey);
      if (existing && existing.color === rd.color) S.arrows.delete(akey);
      else S.arrows.set(akey, { from: rd.startSq, to: endSq, color: rd.color });
      renderArrows();
    }
    return;
  }

  if (S.leftDrag && e.button === 0) {
    const ld = S.leftDrag;
    S.leftDrag = null;
    ghostEl.style.display = "none";

    if (ld.dragging) {
      const el = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".sq");
      const dropSq = el ? el.dataset.sq : null;
      if (dropSq && dropSq !== ld.startSq && !attemptMoveOrPremove(ld.startSq, dropSq)) {
        S.selectedSq = null;
      }
      renderBoard();
    } else {
      S.selectedSq = ld.wasAlreadySelected ? null : ld.startSq;
      renderBoard();
    }
  }
});

window.addEventListener("blur", () => {
  S.rightDrag = null;
  S.leftDrag = null;
  ghostEl.style.display = "none";
  renderArrows();
  renderBoard();
});

$("play-hint").addEventListener("click", e => {
  if (e.target.id === "btn-cancel-pm") { S.premove = null; renderBoard(); }
  else if (e.target.id === "btn-accept-draw") respondDraw(true);
  else if (e.target.id === "btn-decline-draw") respondDraw(false);
});

$("promo-choices").addEventListener("click", e => {
  const btn = e.target.closest("[data-uci]");
  if (!btn || !S.pendingPromo) return;
  const uci = btn.dataset.uci;
  if (S.pendingPromo.isPremove && S.currentGame) {
    S.premove = { gameId: S.currentGame.game_id, uci, from: S.pendingPromo.from, to: S.pendingPromo.to };
    S.pendingPromo = null; S.selectedSq = null;
    renderPromo(); renderBoard();
  } else {
    submitMove(uci, false);
  }
});
$("promo-cancel").addEventListener("click", () => {
  S.pendingPromo = null; S.selectedSq = null;
  renderPromo(); renderBoard();
});

// ---------- Play Panel Events ----------

$("ptab-bot").addEventListener("click", () => {
  S.playTab = "bot";
  $("ptab-bot").classList.add("active");
  $("ptab-human").classList.remove("active");
  $("panel-bot").style.display = "flex";
  $("panel-human").style.display = "none";
  setPlayFeedback("");
});
$("ptab-human").addEventListener("click", () => {
  S.playTab = "human";
  $("ptab-human").classList.add("active");
  $("ptab-bot").classList.remove("active");
  $("panel-human").style.display = "flex";
  $("panel-bot").style.display = "none";
  setPlayFeedback("");
});

$("play-target-select").addEventListener("change", () => {
  $("play-custom-bid").style.display = $("play-target-select").value === "custom" ? "block" : "none";
  renderPlayPanel();
});

$("bot-grid").addEventListener("click", e => {
  const card = e.target.closest("[data-bot-id]");
  if (!card) return;
  S.selectedBotId = card.dataset.botId;
  savePref("mc_bot_level", S.selectedBotId);
  renderPlayPanel();
});

document.querySelectorAll(".color-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    S.botColor = btn.dataset.color;
    savePref("mc_bot_color", S.botColor);
    renderPlayPanel();
  });
});

$("btn-play-bot").addEventListener("click", async () => {
  const ident = selectedTargetIdentity();
  if (!ident.board_id) return setPlayFeedback("Indica un board_id (ej. board_01).", true);
  if (!S.user || ident.isCustom) {
    S.guestBoardId = ident.board_id;
    savePref("mc_board_id", ident.board_id);
  }
  $("btn-play-bot").disabled = true;
  try {
    const r = await fetch("/api/lobby/bot", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        board_id: ident.board_id.startsWith("web:") ? null : ident.board_id,
        player_name: ident.player_name,
        bot_level: S.selectedBotId,
        color: S.botColor,
      }),
    });
    const d = await r.json();
    if (!r.ok) return setPlayFeedback(fmtErr(d.detail, "No se pudo iniciar la partida contra el bot."), true);
    if (d.game?.game_id) {
      S.autoFlippedGameId = null;
      setPlayFeedback(d.status === "in_game" ? `Ya tienes la partida activa ${d.game.game_id}.` : `Partida creada: ${d.game.white_name} vs ${d.game.black_name}`);
      selectGame(d.game.game_id, true);
    }
    refreshAll();
  } catch (_) {
    setPlayFeedback("Error de conexión con el servidor.", true);
  } finally {
    $("btn-play-bot").disabled = false;
  }
});

$("btn-join").addEventListener("click", async () => {
  const ident = selectedTargetIdentity();
  if (!ident.board_id) return setPlayFeedback("Indica un board_id.", true);
  if (!S.user || ident.isCustom) {
    S.guestBoardId = ident.board_id;
    savePref("mc_board_id", ident.board_id);
  }
  try {
    const r = await fetch("/api/lobby/join", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        board_id: ident.board_id.startsWith("web:") ? null : ident.board_id,
        player_name: ident.player_name,
      }),
    });
    const d = await r.json();
    if (!r.ok) return setPlayFeedback(fmtErr(d.detail, "Error al buscar rival."), true);
    if ((d.status === "matched" || d.status === "in_game") && d.game?.game_id) {
      S.autoFlippedGameId = null;
      setPlayFeedback(`Emparejado en ${d.game.game_id}.`);
      selectGame(d.game.game_id, true);
    } else {
      setPlayFeedback(`Buscando rival... (${d.queue_size || 1} en cola)`);
    }
    refreshAll();
  } catch (_) {
    setPlayFeedback("Error al buscar rival.", true);
  }
});

$("btn-leave").addEventListener("click", async () => {
  const ident = selectedTargetIdentity();
  try {
    await fetch("/api/lobby/leave", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: ident.board_id && !ident.board_id.startsWith("web:") ? ident.board_id : null }),
    });
    setPlayFeedback("Saliste de la cola.");
    refreshAll();
  } catch (_) {}
});

$("bid").addEventListener("input", () => {
  S.guestBoardId = $("bid").value.trim();
  savePref("mc_board_id", S.guestBoardId);
  S.selectedSq = null; S.premove = null;
  renderPlayPanel();
  renderBoard();
});
$("pname").addEventListener("input", () => savePref("mc_player_name", $("pname").value.trim()));

$("btn-save-name").addEventListener("click", async () => {
  const ident = selectedTargetIdentity();
  const b = ident.board_id, p = ident.player_name || $("pname").value.trim();
  if (!b || !p) return setPlayFeedback("Indica board_id y nombre.", true);
  if (b.startsWith("web:")) return setPlayFeedback("Tu nombre web viene de la cuenta.", true);
  try {
    const r = await fetch("/api/boards/" + encodeURIComponent(b) + "/profile", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ player_name: p }),
    });
    const d = await r.json();
    if (!r.ok) return setPlayFeedback(fmtErr(d.detail, "Error guardando nombre."), true);
    setPlayFeedback(`Guardado ${b} como "${p}".`);
    refreshAll();
  } catch (_) {
    setPlayFeedback("Error guardando nombre.", true);
  }
});

// ---------- Controls & Auth Events ----------

$("chk-premove").addEventListener("change", e => {
  S.premoveEnabled = Boolean(e.target.checked);
  savePref("mc_premove_on", S.premoveEnabled ? "1" : "0");
  if (!S.premoveEnabled) S.premove = null;
  renderBoard();
});

async function offerDraw() {
  const g = S.currentGame;
  const seatBid = mySeatBoardId(g);
  if (!g || !seatBid) return;
  if (g.draw_offer_by === seatBid) return respondDraw(false);
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(g.game_id) + "/draw/offer", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: seatBid }),
    });
    const d = await r.json();
    if (!r.ok) return toast(fmtErr(d.detail, "No se pudo ofrecer tablas"));
    S.currentGame = d;
    if (d.draw_status === "accepted") {
      S.premove = null;
      toast("Tablas acordadas");
      setTimeout(refreshAll, 200);
    } else if (d.draw_status === "declined") {
      toast("El rival rechazó las tablas");
    } else {
      toast("Oferta de tablas enviada");
    }
    renderBoard();
  } catch (_) {
    toast("Error de red");
  }
}

async function respondDraw(accept) {
  const g = S.currentGame;
  const seatBid = mySeatBoardId(g);
  if (!g || !seatBid) return;
  const wasMine = g.draw_offer_by === seatBid;
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(g.game_id) + "/draw/respond", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: seatBid, accept }),
    });
    const d = await r.json();
    if (!r.ok) return toast(fmtErr(d.detail, "No se pudo responder a tablas"));
    S.currentGame = d;
    if (accept) S.premove = null;
    toast(accept ? "Tablas acordadas" : (wasMine ? "Oferta de tablas cancelada" : "Oferta de tablas rechazada"));
    renderBoard();
    if (d.status === "finished") setTimeout(refreshAll, 200);
  } catch (_) {
    toast("Error de red");
  }
}

$("btn-draw").addEventListener("click", offerDraw);
$("btn-resign").addEventListener("click", async () => {
  const g = S.currentGame;
  const seatBid = mySeatBoardId(g);
  if (!g || !seatBid) return;
  const isAbort = (g.moves || []).length < 2;
  if (!confirm(isAbort ? "¿Abortar esta partida (sin cambio de Elo)?" : "¿Seguro que quieres rendirte?")) return;
  try {
    const r = await fetch("/api/games/" + encodeURIComponent(g.game_id) + "/resign", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: seatBid }),
    });
    const d = await r.json();
    if (!r.ok) return toast(fmtErr(d.detail, "No se pudo finalizar"));
    S.premove = null; S.currentGame = d;
    toast(isAbort ? "Partida abortada" : "Te has rendido");
    refreshAll();
  } catch (_) {
    toast("Error de red");
  }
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
$("btn-live").addEventListener("click", () => stepPly(getViewedState().totalPlies, true));
$("btn-flip").addEventListener("click", () => { S.flipped = !S.flipped; renderBoard(); });
$("btn-refresh").addEventListener("click", refreshAll);
$("btn-copy-link").addEventListener("click", () => {
  if (!S.selectedGameId) return;
  const url = `${location.origin}/?game=${encodeURIComponent(S.selectedGameId)}`;
  navigator.clipboard?.writeText(url).then(() => toast("Enlace copiado")).catch(() => toast(url));
});
$("btn-copy-fen").addEventListener("click", () => {
  navigator.clipboard?.writeText(getViewedState().fen).then(() => toast("FEN copiado")).catch(() => toast("No se pudo copiar FEN"));
});

document.addEventListener("keydown", e => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT") return;
  if (e.key === "ArrowLeft") stepPly(-1);
  else if (e.key === "ArrowRight") stepPly(1);
  else if (e.key.toLowerCase() === "f") { S.flipped = !S.flipped; renderBoard(); }
  else if (e.key === "Escape") {
    S.premove = null; S.pendingPromo = null; S.selectedSq = null;
    S.arrows.clear(); S.highlights.clear();
    renderPromo(); renderBoard();
  }
});

$("tab-login").addEventListener("click", () => {
  S.authMode = "login";
  $("tab-login").classList.add("active");
  $("tab-register").classList.remove("active");
  $("auth-display").style.display = "none";
  $("btn-auth-submit").textContent = "Iniciar sesión";
  setAuthFeedback("");
});
$("tab-register").addEventListener("click", () => {
  S.authMode = "register";
  $("tab-register").classList.add("active");
  $("tab-login").classList.remove("active");
  $("auth-display").style.display = "block";
  $("btn-auth-submit").textContent = "Crear cuenta";
  setAuthFeedback("");
});

async function handleAuthSubmit() {
  const username = $("auth-user").value.trim();
  const password = $("auth-pass").value;
  const display_name = $("auth-display").value.trim();
  if (!username || !password) return setAuthFeedback("Introduce usuario y contraseña.", true);
  const endpoint = S.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
  const body = S.authMode === "register" ? { username, password, display_name: display_name || null } : { username, password };
  try {
    const r = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const d = await r.json();
    if (!r.ok) return setAuthFeedback(fmtErr(d.detail, "Error de autenticación"), true);
    S.token = d.token; S.user = d.user; S.autoFlippedGameId = null;
    savePref("mc_auth_token", S.token);
    $("auth-pass").value = "";
    setAuthFeedback("");
    toast(`Sesión iniciada como ${S.user.display_name}`);
    renderAuth();
    refreshAll();
  } catch (_) {
    setAuthFeedback("Error de conexión", true);
  }
}
$("btn-auth-submit").addEventListener("click", handleAuthSubmit);
$("auth-pass").addEventListener("keydown", e => { if (e.key === "Enter") handleAuthSubmit(); });

$("btn-logout").addEventListener("click", async () => {
  if (S.token) { try { await fetch("/api/auth/logout", { method: "POST", headers: authHeaders() }); } catch (_) {} }
  S.token = ""; S.user = null; S.premove = null; S.selectedSq = null; S.autoFlippedGameId = null;
  savePref("mc_auth_token", "");
  setMeFeedback("");
  renderAuth();
  renderBoard();
});

$("btn-link-board").addEventListener("click", async () => {
  const b = $("link-bid").value.trim();
  if (!b) return setMeFeedback("Indica un board_id (ej. board_01).", true);
  try {
    const r = await fetch("/api/auth/link-board", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: b }),
    });
    const d = await r.json();
    if (!r.ok) return setMeFeedback(fmtErr(d.detail, "No se pudo vincular"), true);
    S.user = d.user;
    $("link-bid").value = "";
    setMeFeedback(`Tablero ${b} vinculado.`);
    renderAuth();
    refreshAll();
  } catch (_) {
    setMeFeedback("Error de conexión", true);
  }
});

$("linked-boards-list").addEventListener("click", async e => {
  const btn = e.target.closest("[data-unlink]");
  if (!btn) return;
  const b = btn.dataset.unlink;
  try {
    const r = await fetch("/api/auth/unlink-board", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ board_id: b }),
    });
    const d = await r.json();
    if (r.ok) { S.user = d.user; setMeFeedback(`Desvinculado ${b}.`); renderAuth(); refreshAll(); }
  } catch (_) {}
});

(async () => {
  await loadMe();
  renderBoard();
  await refreshAll();
  setInterval(pollTick, 1000);
})();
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
