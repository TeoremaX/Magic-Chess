import argparse, json, urllib.request, os, random, shutil, ssl, threading, time
import paho.mqtt.client as mqtt

try:
    import chess
    import chess.engine
except ImportError:
    chess = None

HOST, PORT, CA = "158.158.16.159", 8883, "certs/ca.crt"
INF = 100000
MATE_SCORE = 30000

PIECE_VALUES = {
    1: 100,   # PAWN
    2: 320,   # KNIGHT
    3: 330,   # BISHOP
    4: 500,   # ROOK
    5: 900,   # QUEEN
    6: 20000, # KING
}

# Tablas orientadas desde arriba (fila 8 -> fila 1)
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


def evaluate(board):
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


def move_order_key(board, mv):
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


def qsearch(board, q_depth, alpha, beta, ply):
    in_check = board.is_check()
    if in_check:
        moves = list(board.legal_moves)
        if not moves:
            return -MATE_SCORE + ply
        if q_depth <= 0:
            return evaluate(board)
    else:
        stand_pat = evaluate(board)
        if stand_pat >= beta:
            return beta
        if stand_pat > alpha:
            alpha = stand_pat
        if q_depth <= 0:
            return alpha
        moves = [m for m in board.legal_moves if board.is_capture(m) or m.promotion]

    moves.sort(key=lambda m: move_order_key(board, m), reverse=True)
    for mv in moves:
        board.push(mv)
        score = -qsearch(board, q_depth - 1, -beta, -alpha, ply + 1)
        board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


def negamax(board, depth, q_depth, alpha, beta, ply):
    if board.is_insufficient_material() or board.halfmove_clock >= 100 or board.is_repetition(2):
        return 0
    if depth <= 0:
        return qsearch(board, q_depth, alpha, beta, ply)

    moves = list(board.legal_moves)
    if not moves:
        return (-MATE_SCORE + ply) if board.is_check() else 0

    moves.sort(key=lambda m: move_order_key(board, m), reverse=True)
    for mv in moves:
        board.push(mv)
        score = -negamax(board, depth - 1, q_depth, -beta, -alpha, ply + 1)
        board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


def choose_minimax_move(board, depth, q_depth, noise=0):
    moves = sorted(board.legal_moves, key=lambda m: move_order_key(board, m), reverse=True)
    best_move = moves[0]
    best_score = -INF
    for mv in moves:
        board.push(mv)
        if board.is_checkmate():
            score = MATE_SCORE - 1
        elif board.is_stalemate() or board.is_insufficient_material() or board.halfmove_clock >= 100:
            score = 0
        else:
            score = -negamax(board, depth - 1, q_depth, -INF, INF, 1)
        board.pop()

        jitter = random.randint(-noise, noise) if noise > 0 else random.uniform(-2, 2)
        if score + jitter > best_score:
            best_score = score + jitter
            best_move = mv
    return best_move, best_score


def fmt_score(s):
    if abs(s) >= MATE_SCORE - 100:
        return f"M{'+' if s > 0 else '-'}"
    return f"{s / 100:+.2f}"


def show_board(board):
    if not board:
        return
    print()
    for i, line in enumerate(str(board).splitlines()):
        print(f"  {8 - i}  {line}")
    print("     a b c d e f g h\n")


def parse_move(board, raw):
    raw = raw.strip()
    if not raw:
        return None
    if board is None:
        return raw.lower().replace("x", "").replace("-", "")

    cand = (
        raw.replace("x", "").replace("X", "")
        .replace("-", "").replace(":", "")
        .replace("+", "").replace("#", "")
        .replace("=", "").lower()
    )
    if len(cand) in (4, 5):
        try:
            mv = chess.Move.from_uci(cand)
            if mv in board.legal_moves:
                return mv
        except ValueError:
            pass
    try:
        return board.parse_san(raw)
    except ValueError:
        return None


def build_atomic_actions(board, mv):
    if board is None or isinstance(mv, str):
        uci = mv
        return {"moves": [{"from": uci[:2], "to": uci[2:4]}], "removals": []}

    moves = [{"from": chess.square_name(mv.from_square), "to": chess.square_name(mv.to_square)}]
    removals = []

    if board.is_capture(mv):
        if board.is_en_passant(mv):
            cap_sq = chess.square(chess.square_file(mv.to_square), chess.square_rank(mv.from_square))
        else:
            cap_sq = mv.to_square
        removals.append(chess.square_name(cap_sq))

    if board.is_castling(mv):
        rank = chess.square_rank(mv.from_square)
        if chess.square_file(mv.to_square) == 6:
            moves.append({"from": chess.square_name(chess.square(7, rank)), "to": chess.square_name(chess.square(5, rank))})
        else:
            moves.append({"from": chess.square_name(chess.square(0, rank)), "to": chess.square_name(chess.square(3, rank))})

    return {"moves": moves, "removals": removals}


def check_game_over(board):
    if not board or not board.is_game_over():
        return None
    if board.is_checkmate():
        winner = "negras" if board.turn == chess.WHITE else "blancas"
        return f"Jaque mate ({board.result()}) — ganan {winner}"
    return f"Tablas ({board.result()})"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--id", default="board_01")
    p.add_argument("--name", default="Joel")
    p.add_argument("--mode", choices=["human", "bot", "watch"], default="human")
    p.add_argument("--level", choices=["random", "easy", "medium", "hard", "stockfish"], default="medium")
    p.add_argument("--stockfish", default="", help="Ruta al ejecutable de Stockfish")
    p.add_argument("--elo", type=int, default=0, help="Elo limite para Stockfish (se ajusta al minimo soportado)")
    p.add_argument("--skill", type=int, default=-1, help="Skill Level de Stockfish (0 a 20)")
    p.add_argument("--depth", type=int, default=0, help="Profundidad fija para Stockfish (ej. 1 o 2)")
    p.add_argument("--think-time", type=float, default=0.35, help="Segundos por jugada para Stockfish")
    p.add_argument("--delay", type=float, default=0.5, help="Pausa minima entre jugadas del bot")
    args = p.parse_args()

    engine = None
    if args.mode == "bot" and args.level == "stockfish":
        sf_path = args.stockfish or shutil.which("stockfish")
        if not sf_path or not os.path.exists(sf_path):
            raise SystemExit("No se encontro Stockfish. Indica --stockfish RUTA_AL_EXE o usa --level medium/hard.")
        engine = chess.engine.SimpleEngine.popen_uci(sf_path)
        sf_label = "full"
        if args.skill >= 0:
            skill = max(0, min(20, args.skill))
            engine.configure({"UCI_LimitStrength": False, "Skill Level": skill})
            sf_label = f"skill {skill}"
            print(f"[{args.name}] Stockfish configurado en Skill Level {skill}")
        elif args.elo > 0:
            opt = engine.options.get("UCI_Elo")
            min_elo = opt.min if opt and opt.min is not None else 1320
            max_elo = opt.max if opt and opt.max is not None else 3190
            target = max(min_elo, min(max_elo, args.elo))
            if target != args.elo:
                print(f"[{args.name}] Stockfish no admite Elo {args.elo} (rango {min_elo}-{max_elo}); usando {target}")
            engine.configure({"UCI_LimitStrength": True, "UCI_Elo": target})
            sf_label = f"elo {target}"
            print(f"[{args.name}] Stockfish limitado a Elo {target}")

    lock = threading.Lock()
    state = {"game_id": None, "color": None, "ply": 0, "board": chess.Board() if chess else None}

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"clase-{args.id}-{random.randint(100,999)}")
    c.username_pw_set("magicchess", "magic2026")
    if os.path.exists(CA):
        c.tls_set(ca_certs=CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
    else:
        c.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLSv1_2)
    c.tls_insecure_set(True)

    def send_move(mv, expected_gid, note=""):
        with lock:
            if state["game_id"] != expected_gid:
                return
            board = state["board"]
            uci = mv if isinstance(mv, str) else mv.uci()
            atomic = build_atomic_actions(board, mv)
            state["ply"] += 1
            ply = state["ply"]
            if board and not isinstance(mv, str):
                board.push(mv)
            payload = {
                "event_type": "move",
                "game_id": expected_gid,
                "board_id": args.id,
                "uci": uci,
                "atomic_actions": atomic,
            }
            if not isinstance(mv, str) and mv.promotion:
                payload["game_context"] = {"promoted_to": uci[4]}
            snapshot = board.copy() if board else None

        c.publish(f"magic/v2/games/{expected_gid}/moves/{args.id}/{ply}", json.dumps(payload), qos=1)
        extra = f" (captura {','.join(atomic['removals'])})" if atomic["removals"] else ""
        info = f" [{note}]" if note else ""
        print(f"[{args.name}] -> Envia: {uci}{extra}{info}")
        show_board(snapshot)

    def choose_bot_move(board_copy):
        t0 = time.perf_counter()
        if args.level == "random":
            mv = random.choice(list(board_copy.legal_moves))
            note = "random"
        elif args.level == "easy":
            mv, sc = choose_minimax_move(board_copy, depth=1, q_depth=2, noise=110)
            note = f"easy {fmt_score(sc)}"
        elif args.level == "medium":
            mv, sc = choose_minimax_move(board_copy, depth=2, q_depth=3, noise=0)
            note = f"medium {fmt_score(sc)}"
        elif args.level == "hard":
            mv, sc = choose_minimax_move(board_copy, depth=3, q_depth=4, noise=0)
            note = f"hard {fmt_score(sc)}"
        else:
            limit = chess.engine.Limit(depth=args.depth, time=max(2.0, args.think_time)) if args.depth > 0 else chess.engine.Limit(time=args.think_time)
            res = engine.play(board_copy, limit)
            mv = res.move
            note = f"stockfish {sf_label}" + (f" d{args.depth}" if args.depth > 0 else "")
        elapsed = time.perf_counter() - t0
        if elapsed < args.delay:
            time.sleep(args.delay - elapsed)
        return mv, f"{note}, {elapsed:.2f}s"

    def on_disconnect(cl, ud, fl, rc, pr=None):
        print(f"[{args.name}] Desconectado de MQTT (rc={rc}), reintentando...", flush=True)

    def on_connect(cl, ud, fl, rc, pr=None):
        if rc != 0:
            print(f"[{args.name}] Error MQTT rc={rc}", flush=True)
            return
        lvl = f" ({args.level})" if args.mode == "bot" else ""
        print(f"[{args.name}] Conectado a Azure ({HOST}:{PORT}) en modo {args.mode}{lvl}", flush=True)
        if args.mode == "watch":
            cl.subscribe("magic/v2/games/+/moves/+/+", qos=1)
            return
        with lock:
            active_gid = state["game_id"]
        if active_gid:
            cl.subscribe(f"magic/v2/games/{active_gid}/moves/+/+", qos=1)
            print(f"[{args.name}] Reconectado a partida {active_gid}", flush=True)
            try:
                with urllib.request.urlopen(f"https://magicchess-joel.duckdns.org/api/games/{active_gid}", timeout=3) as resp:
                    gdata = json.loads(resp.read().decode("utf-8"))
                with lock:
                    if state["game_id"] == active_gid and chess and gdata.get("fen"):
                        state["board"] = chess.Board(gdata["fen"])
                        state["ply"] = len(gdata.get("moves") or [])
                    ply_now = state["ply"]
                print(f"[{args.name}] Tablero sincronizado ({ply_now} jug.)", flush=True)
            except Exception as exc:
                print(f"[{args.name}] No se pudo sincronizar tras reconexion: {exc}", flush=True)
            return
        cl.subscribe(f"magic/v2/board/{args.id}/match_start", qos=1)
        cl.publish(f"magic/v2/lobby/presence/{args.id}", json.dumps({"event_type": "presence", "board_id": args.id, "player_name": args.name, "status": "online"}), qos=1)
        cl.publish("magic/v2/lobby/join", json.dumps({"event_type": "find_match", "board_id": args.id, "player_name": args.name}), qos=1)
        print(f"[{args.name}] Buscando partida...", flush=True)

    def on_msg(cl, ud, msg):
        try:
            d = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return
        ev = d.get("event_type") or d.get("event")
        if args.mode == "watch":
            print(f"[ESPECTADOR] {msg.topic} -> {d.get('board_id')} juega {d.get('uci')}")
            return

        if ev == "match_assigned":
            with lock:
                state["game_id"] = d["game_id"]
                state["color"] = d["your_color"]
                state["ply"] = 0
                if chess:
                    state["board"] = chess.Board()
                snapshot = state["board"].copy() if state["board"] else None
            cl.subscribe(f"magic/v2/games/{d['game_id']}/moves/+/+", qos=1)
            print(f"\n[{args.name}] Emparejado en {d['game_id']} como {d['your_color']}")
            show_board(snapshot)

        elif ev == "move" and d.get("board_id") != args.id:
            uci = d.get("uci")
            with lock:
                if not state["game_id"] or (d.get("game_id") and d.get("game_id") != state["game_id"]):
                    return
                state["ply"] += 1
                board = state["board"]
                if board and uci:
                    try:
                        board.push_uci(uci)
                    except ValueError as e:
                        print(f"[{args.name}] Aviso: jugada rival invalida '{uci}' ({e})")
                snapshot = board.copy() if board else None
            print(f"[{args.name}] <- Rival juega: {uci}")
            show_board(snapshot)

    c.on_connect, c.on_disconnect, c.on_message = on_connect, on_disconnect, on_msg
    c.connect(HOST, PORT, 60)
    c.loop_start()

    try:
        while True:
            with lock:
                gid = state["game_id"]
                color = state["color"]
                board = state["board"]
                over = check_game_over(board)
                if board and gid and color:
                    turn_color = "white" if board.turn == chess.WHITE else "black"
                    my_turn = turn_color == color
                else:
                    my_turn = bool(gid and not board)
                board_copy = board.copy() if board else None

            if gid and over:
                print(f"[{args.name}] Fin de partida: {over}")
                break

            if args.mode == "human" and gid and my_turn:
                raw = input(f"[{args.name}] Tu jugada ({color}, ej. d4e5 o Nf3; 'tablero'/'salir'): ").strip()
                cmd = raw.lower()
                if cmd in ("salir", "exit", "quit"):
                    break
                if cmd in ("tablero", "board"):
                    show_board(board_copy)
                    continue
                mv = parse_move(board_copy, raw)
                if mv is None:
                    ejemplos = ", ".join(m.uci() for m in list(board_copy.legal_moves)[:6]) if board_copy else "e2e4"
                    print(f"[{args.name}] Jugada invalida o ilegal: '{raw}'. Algunas legales: {ejemplos}")
                    continue
                send_move(mv, gid)

            elif args.mode == "bot" and gid and my_turn and board_copy:
                print(f"[{args.name}] Calculando jugada...", flush=True)
                try:
                    mv, note = choose_bot_move(board_copy)
                    send_move(mv, gid, note=note)
                except Exception as exc:
                    print(f"[{args.name}] ERROR calculando jugada: {exc}", flush=True)
                    time.sleep(1.0)

            else:
                time.sleep(0.15)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        if engine is not None:
            engine.quit()
        c.loop_stop()
        c.disconnect()


if __name__ == "__main__":
    main()
