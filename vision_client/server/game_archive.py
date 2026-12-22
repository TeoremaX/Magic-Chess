"""Private archive of confirmed moves. No credentials, video or raw observations."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import io
import json
import os
import re
import sqlite3
import threading
import time

import chess
import chess.pgn
import requests
from fastapi import Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from analysis_api import permitted, positions_for, analyse_board

RESULTS = ("1-0", "0-1", "1/2-1/2")
PAGE = 50
SYNC_LOCK = threading.Lock()
RETRY_AFTER = 0.0


@contextmanager
def database(path):
    location = Path(path).with_suffix(".archive.sqlite3")
    location.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(location, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS games (
                id TEXT PRIMARY KEY, source TEXT, mode TEXT, external TEXT,
                date TEXT, white TEXT, black TEXT, result TEXT, start TEXT,
                moves TEXT, plies INTEGER, event TEXT, modified INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS recent ON games(modified DESC, id)")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS lichess_id ON games(external)
                          WHERE mode='lichess' AND external<>''""")
            yield db
    finally:
        db.close()


def clean(text, fallback="?"):
    return re.sub(r'[\x00-\x1f"\\]', ' ', str(text or "")).strip()[:100] or fallback


def store(db, gid, source, mode, external, date, white, black, result, board, event, stamp):
    moves = " ".join(m.uci() for m in board.move_stack)
    if not moves:
        return 0
    values = (gid, source, mode, external, clean(date), clean(white), clean(black),
              result, board.root().fen(), moves, len(board.move_stack), clean(event), stamp)
    if source != "board":
        if gid.startswith("export:"):
            _, original, gid = gid.split(":")
            if db.execute("SELECT 1 FROM games WHERE id=? AND start=? AND moves=? AND result=?",
                          (original, board.root().fen(), moves, result)).fetchone():
                return 0
        return db.execute("INSERT OR IGNORE INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", values).rowcount
    # The physical copy has priority over a previously imported Lichess game.
    if mode == "lichess" and external:
        db.execute("DELETE FROM games WHERE mode='lichess' AND external=? AND source!='board'", (external,))
    return db.execute("""INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET moves=excluded.moves, plies=excluded.plies,
        result=excluded.result, modified=excluded.modified
        WHERE games.moves<>excluded.moves OR games.result<>excluded.result""", values).rowcount


def save_board(path, gid, date, mode, match, board, result):
    if not board.move_stack:
        return
    white, black = "Blancas", "Negras"
    if mode == "engine":
        white, black = ("Stockfish", "Negras") if match.get("color") == "black" else ("Blancas", "Stockfish")
    elif mode != "local":
        white = match.get("player_name") or os.getenv("VISION_PLAYER_NAME") or "Local"
        black = match.get("opponent") or match.get("peer") or "Rival"
        if match.get("color") == "black":
            white, black = black, white
    external = str(match.get("game", ""))[:8] if mode == "lichess" else ""
    with database(path) as db:
        store(db, gid, "board", mode, external, date, white, black,
              result if result in RESULTS else "*", board, "Magic Chess", time.time_ns() // 1000000)


def replay(row):
    board = chess.Board(row["start"])
    for uci in row["moves"].split():
        board.push_uci(uci)
    return board


def export_pgn(row):
    game = chess.pgn.Game.from_board(replay(row))
    site = "https://lichess.org/" + row["external"] if row["mode"] == "lichess" else "Magic Chess"
    game.headers.update(Event=row["event"], Date=row["date"], White=row["white"],
                        Black=row["black"], Result=row["result"], Site=site)
    game.headers["MagicChessID"] = row["id"]
    return str(game) + "\n"


class Mainline(chess.pgn.GameBuilder):
    def begin_variation(self):
        return chess.pgn.SKIP

    def end_variation(self):
        # A skipped variation never pushed a node onto GameBuilder's stack.
        pass

    def handle_error(self, error):
        self.game.errors.append(error)


def parse(text):
    stream = io.StringIO(text.lstrip("\ufeff"))
    records = []
    skipped = 0
    while True:
        game = chess.pgn.read_game(stream, Visitor=Mainline)
        if game is None:
            break
        if len(records) + skipped >= 500:
            raise ValueError("Máximo de 500 partidas por archivo.")
        try:
            b = game.board()
            if game.errors or type(b) is not chess.Board or b.chess960 or not b.is_valid():
                raise ValueError()
            for move in game.mainline_moves():
                if not move or move not in b.legal_moves or b.is_game_over() or len(b.move_stack) >= 1500:
                    raise ValueError()
                b.push(move)
            h = game.headers
            result = h.get("Result", "*")
            if not b.move_stack or result not in (*RESULTS, "*"):
                raise ValueError()
            if b.is_game_over():
                if result not in ("*", b.result()):
                    raise ValueError()
                result = b.result()
            site = re.fullmatch(r"https?://(?:www\.)?lichess\.org/([\w-]{8})(?:/(?:white|black))?/?", h["Site"])
            ext = site.group(1) if site else ""
            fields = [h["Date"], h["White"], h["Black"], result, b.root().fen(),
                      [m.uci() for m in b.move_stack], h["Event"], h["Site"], h["Round"], h.get("UTCTime")]
            gid = sha256(json.dumps(fields).encode()).hexdigest()
            original = h.get("MagicChessID", "")
            if re.fullmatch(r"[a-zA-Z0-9-]{1,64}", original):
                gid = f"export:{original}:{gid}"
            records.append((gid, "pgn", "lichess" if ext else "pgn", ext, h["Date"],
                            h["White"], h["Black"], result, b, h["Event"], int(time.time()*1000)))
        except (ValueError, KeyError):
            skipped += 1
    return records, skipped


def insert_batch(path, records, skipped):
    with database(path) as db:
        added = sum(store(db, *row) for row in records)
    return {"added": added, "duplicates": len(records)-added, "skipped": skipped}


def fetch_lichess(user, until):
    global RETRY_AFTER
    params = {"max": PAGE, "finished": "true", "ongoing": "false", "sort": "dateDesc",
              "moves": "true", "clocks": "false", "evals": "false", "opening": "false"}
    if until:
        params["until"] = until
    with requests.get("https://lichess.org/api/games/user/" + user, params=params,
                      headers={"Accept": "application/x-ndjson"}, timeout=(5, 15),
                      stream=True, allow_redirects=False) as response:
        if response.status_code == 429:
            RETRY_AFTER = time.monotonic() + 60
            raise HTTPException(429, "Lichess pide esperar al menos un minuto.")
        if response.status_code != 200:
            raise HTTPException(502, "Lichess no pudo exportar las partidas. Comprueba el usuario.")
        data = []
        for line in response.iter_lines():
            if line:
                data.append(json.loads(line))
            if len(data) == PAGE:
                break
    return data


def from_lichess(g):
    if g.get("variant") != "standard" or g.get("status") in (None, "created", "started", "aborted", "noStart"):
        raise ValueError()
    ext = g["id"]
    if not re.fullmatch(r"[a-zA-Z0-9]{8}", ext):
        raise ValueError()
    stamp = int(g["createdAt"])
    date = datetime.fromtimestamp(stamp/1000, timezone.utc).strftime("%Y.%m.%d")
    board = chess.Board()
    for san in g["moves"].split():
        if board.is_game_over() or not board.push_san(san):
            raise ValueError()
    if not board.move_stack:
        raise ValueError()
    def name(color):
        p = g["players"][color]
        return p.get("user", {}).get("name") or p.get("name") or ("Stockfish" if "aiLevel" in p else "?")
    result = {"black": "0-1", "white": "1-0"}.get(g.get("winner"), "1/2-1/2" if g["status"] in ("draw", "stalemate") else "*")
    if board.is_game_over():
        result = board.result()
    return ("lichess-" + ext, "lichess", "lichess", ext, date, name("white"), name("black"),
            result, board, "Lichess", stamp)


class ImportPGN(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)


def register_archive(core):
    app, deps = core.app, [Depends(core.auth)]

    def item(gid):
        with database(core.PATH) as db:
            row = db.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
        if not row:
            raise HTTPException(404, "Partida no encontrada.")
        return row

    def policy(row):
        with core.lock:
            s = core.status()
            return (not core.switching and permitted(s["mode"], s.get("outcome"))
                    and (row["mode"] not in ("lichess", "azure", "remote") or row["result"] in RESULTS))

    @app.get("/api/archive", dependencies=deps)
    def listing(q: str = Query("", max_length=100), source: str = "", offset: int = Query(0, ge=0)):
        where = """WHERE (?='' OR source=? OR mode=?)
                   AND instr(lower(white||' '||black||' '||event||' '||date||' '||external||' '||mode),lower(?))>0"""
        args = (source, source, source, q.strip())
        with database(core.PATH) as db:
            total = db.execute("SELECT count(*) FROM games " + where, args).fetchone()[0]
            rows = db.execute("""SELECT id,source,mode,date,white,black,result,plies,event,modified
                FROM games """ + where + " ORDER BY modified DESC,id LIMIT 20 OFFSET ?", (*args,offset)).fetchall()
        return dict(total=total, games=[dict(r, current=r["id"] == core.game_id) for r in rows])

    @app.post("/api/archive/import", dependencies=deps)
    def upload(body: ImportPGN):
        try:
            games, skipped = parse(body.text)
        except (ValueError, IndexError, KeyError, RecursionError) as exc:
            raise HTTPException(400, "PGN no válido o demasiado largo. Máximo de 500 partidas.") from exc
        if not games:
            raise HTTPException(400, "No hay partidas válidas de ajedrez estándar.")
        return insert_batch(core.PATH, games, skipped)

    @app.post("/api/archive/lichess", dependencies=deps)
    def sync(until: int | None = Query(None, ge=1)):
        user = os.getenv("VISION_LICHESS_USER", "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,30}", user):
            raise HTTPException(400, "Configura tu usuario de Lichess en Ajustes y reinicia el servidor.")
        if time.monotonic() < RETRY_AFTER or not SYNC_LOCK.acquire(False):
            raise HTTPException(429, "Espera antes de volver a sincronizar con Lichess.")
        try:
            data = fetch_lichess(user, until)
            records = []
            for g in data:
                try:
                    records.append(from_lichess(g))
                except (KeyError, ValueError, TypeError, OverflowError):
                    continue
            cursor = min(int(g["createdAt"]) for g in data)-1 if len(data)==PAGE else None
            return dict(**insert_batch(core.PATH, records, len(data)-len(records)), until=cursor)
        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            raise HTTPException(502, "No se pudo leer el historial público de Lichess.") from exc
        finally:
            SYNC_LOCK.release()

    @app.get("/api/archive/{gid}/pgn", dependencies=deps, response_class=PlainTextResponse)
    def download(gid: str):
        return export_pgn(item(gid))

    @app.get("/api/archive/{gid}", dependencies=deps)
    def history(gid: str):
        row = item(gid)
        return {"revision": row["modified"], "allowed": policy(row), "positions": positions_for(replay(row)),
                "title": f'{row["white"]} – {row["black"]} · {row["result"]}'}

    @app.get("/api/archive/{gid}/evaluate", dependencies=deps)
    def evaluate(gid: str, revision: int, ply: int = Query(ge=0), quality: str = "fast"):
        def check():
            row = item(gid)
            if revision != row["modified"]:
                raise HTTPException(409, "La partida ha cambiado. Ábrela de nuevo.")
            if not policy(row):
                raise HTTPException(403, "Motor desactivado durante partidas remotas en curso.")
            return row
        result = analyse_board(replay(check()), ply, quality)
        check()
        return dict(**result, revision=revision, ply=ply, quality=quality)
