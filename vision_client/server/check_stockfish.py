"""Check the real UCI engine without changing the saved match."""
import os
from pathlib import Path
from dotenv import load_dotenv
import chess
import chess.engine

load_dotenv(Path(__file__).with_name(".env"))
path = os.getenv("VISION_STOCKFISH", "stockfish")
board = chess.Board()
board.push_uci("e2e4")
try:
    with chess.engine.SimpleEngine.popen_uci(path, timeout=5) as engine:
        result = engine.play(board, chess.engine.Limit(time=0.3))
        if result.move not in board.legal_moves:
            raise RuntimeError("El motor no devolvio una respuesta legal")
        print("Motor:", engine.id.get("name", "UCI"))
        print("Stockfish OK | e2e4 ->", result.move.uci())
except Exception as exc:
    raise SystemExit(f"ERROR Stockfish: {exc}")
