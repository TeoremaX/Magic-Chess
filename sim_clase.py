import argparse, json, os, random, ssl, time
import paho.mqtt.client as mqtt

try:
    import chess
except ImportError:
    chess = None

HOST, PORT, CA = "158.158.16.159", 8883, "certs/ca.crt"

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--id", default="board_01")
    p.add_argument("--name", default="Joel")
    p.add_argument("--mode", choices=["human", "bot", "watch"], default="human")
    args = p.parse_args()

    state = {"game_id": None, "color": None, "ply": 0, "board": chess.Board() if chess else None}

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"clase-{args.id}-{random.randint(100,999)}")
    c.username_pw_set("magicchess", "magic2026")
    if os.path.exists(CA):
        c.tls_set(ca_certs=CA, cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLSv1_2)
    else:
        c.tls_set(cert_reqs=ssl.CERT_NONE, tls_version=ssl.PROTOCOL_TLSv1_2)
    c.tls_insecure_set(True)

    def send_move(uci):
        gid = state["game_id"]
        state["ply"] += 1
        if state["board"] and uci:
            state["board"].push_uci(uci)
        payload = {
            "event_type": "move",
            "game_id": gid,
            "board_id": args.id,
            "uci": uci,
            "atomic_actions": {"moves": [{"from": uci[:2], "to": uci[2:4]}], "removals": []},
        }
        c.publish(f"magic/v2/games/{gid}/moves/{args.id}/{state['ply']}", json.dumps(payload), qos=1)
        print(f"[{args.name}] -> Envia: {uci}")

    def maybe_bot_move():
        if args.mode != "bot" or not state["board"] or state["board"].is_game_over():
            return
        turn = "white" if state["board"].turn == chess.WHITE else "black"
        if turn == state["color"]:
            time.sleep(1.0)
            move = random.choice(list(state["board"].legal_moves))
            send_move(move.uci())

    def on_connect(cl, ud, fl, rc, pr=None):
        print(f"[{args.name}] Conectado a Azure ({HOST}:{PORT}) en modo {args.mode}")
        if args.mode == "watch":
            cl.subscribe("magic/v2/games/+/moves/+/+", qos=1)
            return
        cl.subscribe(f"magic/v2/board/{args.id}/match_start", qos=1)
        cl.publish(f"magic/v2/lobby/presence/{args.id}", json.dumps({"event_type": "presence", "board_id": args.id, "player_name": args.name, "status": "online"}), qos=1)
        cl.publish("magic/v2/lobby/join", json.dumps({"event_type": "find_match", "board_id": args.id, "player_name": args.name}), qos=1)
        print(f"[{args.name}] Buscando partida...")

    def on_msg(cl, ud, msg):
        d = json.loads(msg.payload.decode("utf-8"))
        ev = d.get("event_type") or d.get("event")
        if args.mode == "watch":
            print(f"[ESPECTADOR] {msg.topic} -> {d.get('board_id')} juega {d.get('uci')}")
            return
        if ev == "match_assigned":
            state["game_id"] = d["game_id"]
            state["color"] = d["your_color"]
            state["ply"] = 0
            if chess:
                state["board"] = chess.Board()
            cl.subscribe(f"magic/v2/games/{state['game_id']}/moves/+/+", qos=1)
            print(f"[{args.name}] Emparejado en {state['game_id']} como {state['color']}")
            maybe_bot_move()
        elif ev == "move" and d.get("board_id") != args.id:
            uci = d.get("uci")
            state["ply"] += 1
            if state["board"] and uci:
                state["board"].push_uci(uci)
            print(f"[{args.name}] <- Rival juega: {uci}")
            maybe_bot_move()

    c.on_connect, c.on_message = on_connect, on_msg
    c.connect(HOST, PORT, 60)
    c.loop_start()

    try:
        while True:
            if args.mode == "human" and state["game_id"]:
                uci = input(f"[{args.name}] Tu jugada UCI (ej. e2e4): ").strip()
                if uci:
                    send_move(uci)
            else:
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        c.loop_stop()
        c.disconnect()

if __name__ == "__main__":
    main()
