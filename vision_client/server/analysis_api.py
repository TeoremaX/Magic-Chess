"""Read-only Stockfish analysis of confirmed positions. No changes to the physical game."""
from functools import lru_cache
import os
import threading
from fastapi import Depends, HTTPException, Query

ANALYSIS_SECONDS = 0.35
ANALYSIS_LOCK = threading.Lock()


def permitted(mode, outcome):
    # No engine assistance while a network game is in progress.
    return mode in ("local", "engine") or bool(outcome)


def snapshot(core, revision):
    with core.lock:
        s = core.status()
        if core.switching or s["revision"] != revision:
            raise HTTPException(409, "La partida ha cambiado. Actualiza el analisis.")
        return s, core.board.copy(stack=True)


def positions_for(board):
    replay = board.root()
    result = [{"fen": replay.fen(), "uci": None, "san": None, "ply": 0}]
    for i, move in enumerate(board.move_stack, 1):
        san = replay.san(move)
        replay.push(move)
        result.append({"fen": replay.fen(), "uci": move.uci(), "san": san, "ply": i})
    return result


@lru_cache(maxsize=256)
def evaluate(path, initial_fen, moves):
    import chess
    import chess.engine
    board = chess.Board(initial_fen)
    for uci in moves:
        board.push_uci(uci)
    outcome = board.outcome()
    if outcome is not None:
        return {"cp": 0 if outcome.winner is None else None, "mate": None,
                "winner": "white" if outcome.winner is True else "black" if outcome.winner is False else None,
                "terminal": True, "result": outcome.result(), "depth": None,
                "best": None, "line": "", "seconds": 0}
    with chess.engine.SimpleEngine.popen_uci(path, timeout=5) as engine:
        options = {}
        if "Threads" in engine.options:
            options["Threads"] = 1
        if "Hash" in engine.options:
            options["Hash"] = 32
        if options:
            engine.configure(options)
        info = engine.analyse(board, chess.engine.Limit(time=ANALYSIS_SECONDS))
        score = info["score"].white()
        pv = info.get("pv", [])
        return {"cp": score.score(), "mate": score.mate(), "winner": None,
                "terminal": False, "result": None, "depth": info.get("depth"),
                "best": board.san(pv[0]) if pv else None,
                "line": board.variation_san(pv[:6]) if pv else "", "seconds": ANALYSIS_SECONDS}


def register_analysis(core):
    @core.app.get("/api/analysis/history", dependencies=[Depends(core.auth)])
    def history(revision: int = Query(ge=0)):
        s, board = snapshot(core, revision)
        return {"revision": revision, "allowed": permitted(s["mode"], s.get("outcome")),
                "positions": positions_for(board)}

    @core.app.get("/api/analysis/evaluate", dependencies=[Depends(core.auth)])
    def evaluation(revision: int = Query(ge=0), ply: int = Query(ge=0)):
        s, board = snapshot(core, revision)
        if not permitted(s["mode"], s.get("outcome")):
            raise HTTPException(403, "Analisis desactivado durante partidas remotas en curso.")
        if ply > len(board.move_stack):
            raise HTTPException(400, "Solo se analizan posiciones confirmadas.")
        root = board.root().fen()
        moves = tuple(m.uci() for m in board.move_stack[:ply])
        if not ANALYSIS_LOCK.acquire(blocking=False):
            raise HTTPException(429, "Stockfish esta analizando otra posicion.")
        try:
            try:
                result = evaluate(os.getenv("VISION_STOCKFISH", "stockfish"), root, moves)
            except Exception as exc:
                raise HTTPException(503, f"Stockfish no disponible: {exc}") from exc
        finally:
            ANALYSIS_LOCK.release()
        # A reset/mode switch while UCI ran must never expose an old result as current.
        latest, _ = snapshot(core, revision)
        if not permitted(latest["mode"], latest.get("outcome")):
            raise HTTPException(403, "Analisis desactivado durante partidas remotas en curso.")
        return {**result, "revision": revision, "ply": ply}
