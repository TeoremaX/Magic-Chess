import os
import threading
from pathlib import Path
import chess

from arbiter import ChessArbiter
from lichess_adapter import LichessAdapter


def cargar_token_env() -> str:
    token = os.environ.get("LICHESS_TOKEN", "").strip()
    if token:
        return token
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("LICHESS_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def aplicar_jugada_en_sensores(bb_actual: int, board: chess.Board, uci: str) -> int:
    """Simula el cambio físico de imanes en los 64 sensores Hall al mover una pieza."""
    move = chess.Move.from_uci(uci)
    bb = bb_actual & ~(1 << move.from_square)
    if board.is_en_passant(move):
        ep_sq = chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
        bb &= ~(1 << ep_sq)
    bb |= 1 << move.to_square
    if board.is_castling(move):
        if move.to_square == chess.G1:
            bb = (bb & ~(1 << chess.H1)) | (1 << chess.F1)
        elif move.to_square == chess.C1:
            bb = (bb & ~(1 << chess.A1)) | (1 << chess.D1)
        elif move.to_square == chess.G8:
            bb = (bb & ~(1 << chess.H8)) | (1 << chess.F8)
        elif move.to_square == chess.C8:
            bb = (bb & ~(1 << chess.A8)) | (1 << chess.D8)
    return bb


def main() -> None:
    token = cargar_token_env()
    if not token:
        token = input("Pega tu LICHESS_TOKEN (scope board:play): ").strip()

    nivel = int(input("Nivel del bot Lichess (1-8) [2]: ").strip() or "2")
    con_reloj = input("¿Jugar con reloj 10+0? (s/n) [s]: ").strip().lower() != "n"

    arbiter = ChessArbiter()
    physical_bb = arbiter.board.occupied
    lock = threading.Lock()
    turno_humano = threading.Event()

    def al_recibir_estado(state: dict) -> None:
        nonlocal physical_bb
        with lock:
            moves = state.get("moves", [])
            if len(moves) > len(arbiter.board.move_stack):
                ultima = moves[-1]
                physical_bb = aplicar_jugada_en_sensores(physical_bb, arbiter.board, ultima)
                info = arbiter.sync_external_move(ultima)
                w_sec = (state.get("wtime") or 0) // 1000
                b_sec = (state.get("btime") or 0) // 1000
                print(f"\n[BOT LICHESS] Juega: {ultima} (captura={info['is_capture']}) | Reloj B:{w_sec}s N:{b_sec}s")
                print(arbiter.board)
                if info["game_over"]:
                    print(f"FIN DE PARTIDA: {info['result']}")

            if not arbiter.board.is_game_over() and arbiter.board.turn == chess.WHITE:
                turno_humano.set()

    adapter = LichessAdapter(token=token, on_state=al_recibir_estado)
    game_id = adapter.challenge_ai(
        level=nivel,
        color="white",
        clock_limit_sec=600 if con_reloj else None,
        clock_increment_sec=0,
    )
    print(f"\nPartida creada en Lichess: https://lichess.org/{game_id}\n")
    print(arbiter.board)
    turno_humano.set()

    try:
        while not arbiter.board.is_game_over():
            if not turno_humano.wait(timeout=0.5):
                continue

            cmd = input("\nTu jugada física libre (ej. e2e4) o 'salir': ").strip()
            if cmd == "salir":
                print("Abortando/abandonando partida en Lichess...")
                adapter.abort_or_resign()
                break

            with lock:
                try:
                    move_obj = chess.Move.from_uci(cmd)
                    # En capturas simulamos los 3 estados físicos de los sensores Hall
                    if arbiter.board.is_capture(move_obj):
                        bb_sin_origen = physical_bb & ~(1 << move_obj.from_square)
                        arbiter.update_sensors(bb_sin_origen)
                        if not arbiter.board.is_en_passant(move_obj):
                            arbiter.update_sensors(bb_sin_origen & ~(1 << move_obj.to_square))

                    nuevo_bb = aplicar_jugada_en_sensores(physical_bb, arbiter.board, cmd)
                    res = arbiter.update_sensors(nuevo_bb)
                    if res["status"] == "LEGAL_MOVE":
                        physical_bb = nuevo_bb
                        turno_humano.clear()
                        adapter.submit_move(res["uci"])
                        print(f"[ÁRBITRO OK] Enviada a Lichess: {res['uci']}")
                        print(arbiter.board)
                    elif res["status"] == "PROMOTION_REQUIRED":
                        pieza = input("Coronación -> elige pieza (q/r/b/n): ").strip() or "q"
                        res_p = arbiter.confirm_promotion(pieza)
                        if res_p["status"] == "LEGAL_MOVE":
                            physical_bb = nuevo_bb
                            turno_humano.clear()
                            adapter.submit_move(res_p["uci"])
                            print(f"[ÁRBITRO OK] Enviada a Lichess: {res_p['uci']}")
                            print(arbiter.board)
                    else:
                        # Devolvemos la pieza simulada a su casilla original para limpiar el estado
                        arbiter.update_sensors(physical_bb)
                        print(f"[ÁRBITRO RECHAZA] {res}")
                except Exception as e:
                    arbiter.update_sensors(physical_bb)
                    print(f"Entrada no válida ({e}). Usa formato UCI como e2e4.")
    finally:
        adapter.stop()


if __name__ == "__main__":
    main()