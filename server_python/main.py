"""Run `python -m server_python.main` on PC during development or on Pi.

Runtime dependencies: local Mosquitto, python-chess, paho-mqtt, FastAPI.
Remote integration enabled only by corresponding environment configuration.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import random
import time
from threading import Timer
import requests
import uvicorn
from server_python.azure_adapter import AzureRemoteAdapter
from server_python.config import Settings
from server_python.session_manager import GameSession, SessionError
from server_python.serial_hmi_bridge import SerialHMIBridge
from server_python.mqtt_client import MQTTTransport
from server_python.printer_driver import PrinterMotorWorker
from server_python.remote_board_adapter import RemoteBoardAdapter
from server_python.lichess_adapter import LichessAdapter
from server_python.engine_client import EngineClient
from server_python.web_app import create_app
from engine_core.engine import choose_move

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOG = logging.getLogger(__name__)

HMI_MODE_MAP = {
    0: "remote",
    1: "engine",
    2: "local",
    3: "demo",
    "remote": "remote",
    "engine": "engine",
    "local": "local",
    "demo": "demo",
    "lichess_online": "remote",
    "offline_ai": "engine",
    "local_2p": "local",
}


def normalize_hmi_mode(value) -> str:
    if type(value) is int and value in HMI_MODE_MAP:
        return HMI_MODE_MAP[value]
    if isinstance(value, str):
        key = value.strip().lower()
        if key == "lichess_ai":
            raise ValueError("HMI mode 'lichess_ai' is not supported yet")
        if key in HMI_MODE_MAP:
            return HMI_MODE_MAP[key]
    raise ValueError(f"Unsupported HMI game mode: {value!r}")


def normalize_hmi_color(value, legacy_sub=None) -> str:
    if value is None and legacy_sub is not None:
        if type(legacy_sub) is int and legacy_sub in (0, 1):
            return "white" if legacy_sub == 0 else "black"
        raise ValueError(f"Unsupported legacy HMI color selector: {legacy_sub!r}")
    if isinstance(value, str):
        color = value.strip().lower()
        if color in ("white", "black"):
            return color
        if color == "random":
            return random.choice(("white", "black"))
    raise ValueError(f"Unsupported HMI color: {value!r}")


def cancel_hmi_search(azure, publish_ui) -> bool:
    if azure is None:
        publish_ui({"event": "search_cancel_failed", "reason": "Azure matchmaking is disabled"})
        return False
    try:
        result = azure.cancel_search()
    except RuntimeError as exc:
        LOG.warning("Azure matchmaking cancellation failed: %s", exc)
        publish_ui({"event": "search_cancel_failed", "reason": str(exc)})
        return False
    if result.get("status") == "left":
        publish_ui({"event": "search_cancelled"})
        return True
    publish_ui({
        "event": "search_cancel_failed",
        "reason": "A match may already have been assigned; waiting for its assignment event",
    })
    return False


def abort_external_game(mode: str, azure, lichess) -> str:
    if mode == "remote" and azure is not None and azure.match_id:
        azure.resign_active_match()
        return "pending"
    if mode == "lichess" and lichess is not None and lichess.game_id:
        lichess.abort_or_resign()
        return "complete"
    raise SessionError("Abort is supported only for an active Azure or Lichess game")


def main():
    settings = Settings()
    if not os.getenv("MAGIC_ADMIN_TOKEN") or os.getenv("MAGIC_ADMIN_TOKEN") == "GENERATE_A_LONG_RANDOM_SECRET":
        raise RuntimeError("Set a strong random MAGIC_ADMIN_TOKEN before starting the HTTP control service")
    base = f"magic/{settings.board_id}"
    pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="magic-outbound")
    outbound = {"remote": None, "lichess": None, "engine": None, "azure": None}
    local_transport = None
    pending_promo_candidates: list[str] = []

    printer_worker = None

    def send_motor(message: dict):
        local_transport.publish(f"{base}/motor/command", message, qos=1)
        if printer_worker is not None:
            printer_worker.handle_command(message)

    def on_human_move(uci: str, event: dict):
        if (session.mode == "remote" and outbound.get("azure")
                and outbound["azure"].match_id):
            def send_azure_move():
                try:
                    outbound["azure"].send_move(uci, session.board.fen(), event=event)
                    publish_ui(
                        {"event": "move_update", "uci": uci,
                         "turn": "white" if session.board.turn else "black"})
                except Exception:
                    LOG.exception("Azure move publication failed")
                    with session.lock:
                        session.error = "Azure move publish failed; reconcile both boards"
            pool.submit(send_azure_move)
        elif session.mode == "remote" and outbound["remote"]:
            def send_remote():
                try:
                    outbound["remote"].send(event)
                except Exception:
                    LOG.exception("Remote publication failed")
                    with session.lock:
                        session.error = "Remote move publish failed; reconcile both boards"
            pool.submit(send_remote)
        elif session.mode == "lichess" and outbound["lichess"]:
            pool.submit(submit_lichess, uci)
        # Engine mode: can request an engine reply manually or automatically.
        elif session.mode == "engine":
            pool.submit(play_engine)

    def submit_lichess(uci: str):
        try:
            outbound["lichess"].submit_move(uci)
        except Exception:
            LOG.exception("Lichess submission failed; physical and remote state require reconciliation")
            with session.lock:
                session.error = "Lichess move submission failed; check official game before continuing"

    def read_printer_position():
        if printer_worker is None:
            raise SessionError("Printer bridge is disabled")
        return printer_worker.printer.get_toolhead_position()

    session = GameSession(
        settings,
        motor_publish=send_motor,
        on_human_move=on_human_move,
        position_reader=read_printer_position,
    )

    #Inicializamos el driver de Marlin
    def publish_motor_status(status_msg: dict):
        local_transport.publish(f"{base}/motor/status", status_msg, qos=1)

    if settings.printer_enabled:
        printer_worker = PrinterMotorWorker(settings, publish_motor_status)

    def confirm_human():
        result = session.confirm_human()
        LOG.info("Physical confirmation: %s", result)
        candidates = result.get("candidates", [])
        if (result.get("status") == "ambiguous" and candidates
                and all(len(candidate) == 5 for candidate in candidates)):
            pending_promo_candidates[:] = candidates
            publish_ui({"event": "promotion_required"})
        return result

    def local_handler(topic: str, msg: dict):
        try:
            if topic == f"{base}/sensors":
                session.receive_sensors(msg)
            elif topic == f"{base}/motor/status":
                session.receive_motor_status(msg)
            elif topic == f"{base}/button" and msg.get("event_type") == "confirm":
                confirm_human()
            elif topic == f"{base}/ui/event":
                event = msg.get("event")
                if event == "find_match":
                    requested_mode = msg.get("mode")
                    try:
                        if (requested_mode is not None
                                and normalize_hmi_mode(requested_mode) != "remote"):
                            raise ValueError("find_match requires a remote matchmaking mode")
                    except ValueError as exc:
                        LOG.warning("Rejected HMI matchmaking request: %s", exc)
                        publish_ui({"event": "start_rejected", "reason": str(exc)})
                        return
                    if outbound["azure"] is None:
                        LOG.warning("Rejected HMI matchmaking request: Azure remote matchmaking is disabled")
                        publish_ui({
                            "event": "start_rejected",
                            "reason": "Azure remote matchmaking is disabled",
                        })
                        return
                    with session.lock:
                        if not session.history:
                            session.mode = "remote"
                    outbound["azure"].find_match()
                elif event == "start_game":
                    try:
                        raw_mode = msg.get("mode")
                        mode = normalize_hmi_mode(raw_mode)
                        color = None
                        if mode in ("engine", "local"):
                            legacy_sub = msg.get("sub", 0) if type(raw_mode) is int else None
                            color = normalize_hmi_color(msg.get("color"), legacy_sub=legacy_sub)
                    except ValueError as exc:
                        LOG.warning("Rejected HMI start request: %s", exc)
                        publish_ui({"event": "start_rejected", "reason": str(exc)})
                        return
                    if mode == "remote" and outbound["azure"] is None:
                        LOG.warning("Rejected HMI start request: Azure remote matchmaking is disabled")
                        publish_ui({
                            "event": "start_rejected",
                            "reason": "Azure remote matchmaking is disabled",
                        })
                        return
                    with session.lock:
                        session.mode = mode
                    if mode in ("engine", "local"):
                        session.set_board_color(color)
                        publish_ui({"event": "color_assigned", "your_color": color})
                    if mode == "remote":
                        outbound["azure"].find_match()
                elif event == "cancel_search":
                    cancel_hmi_search(outbound["azure"], publish_ui)
                elif event == "abort_game":
                    try:
                        abort_status = abort_external_game(
                            session.mode, outbound["azure"], outbound["lichess"])
                    except (SessionError, RuntimeError, requests.RequestException) as exc:
                        LOG.warning("HMI abort rejected: %s", exc)
                        publish_ui({"event": "abort_rejected", "reason": str(exc)})
                    else:
                        if abort_status == "complete":
                            restore_result = session.on_game_ended("abort")
                            publish_ui({"event": "game_ended", "reset": restore_result,
                                        "reset_notice": "Graveyard restore scheduled if enabled; full reset requires explicit operator action"})
                elif event in ("confirm", "clock_tap"):
                    confirm_human()
                elif event == "promotion_selected":
                    piece = msg.get("piece", "q")
                    if (session.pending
                            and session.pending["state"] == "awaiting_promotion_confirmation"):
                        session.confirm_promotion_swap()
                    elif pending_promo_candidates:
                        chosen = next(
                            (candidate for candidate in pending_promo_candidates
                             if candidate.endswith(piece)),
                            None)
                        if chosen is None:
                            raise SessionError("Selected promotion piece has no matching move")
                        pending_promo_candidates.clear()
                        LOG.info("Promotion confirmation: %s", session.confirm_human(uci=chosen))
                elif event == "voice_move":
                    uci = msg.get("uci")
                    if not isinstance(uci, str):
                        raise SessionError("Voice move requires a UCI move")
                    result = session.accept_voice_move(uci)
                    publish_ui({"event": "voice_move_scheduled", "uci": result["uci"]})
                elif event == "command" and msg.get("cmd") == "home_reset":
                    session.start_homing()
            elif topic == f"{base}/engine/response" and outbound["engine"]:
                outbound["engine"].receive(msg)
        except (SessionError, ValueError) as exc:
            LOG.warning("Rejected internal event: %s", exc)

    hmi_bridge = SerialHMIBridge(
        settings.hmi_serial_port, settings.hmi_serial_baud,
        lambda msg: local_handler(f"{base}/ui/event", msg))

    local_transport = MQTTTransport(
        host=settings.mqtt_host, port=settings.mqtt_port,
        client_id=f"magic-server-{settings.board_id}",
        username=settings.mqtt_username, password=settings.mqtt_password,
        tls=settings.mqtt_tls,
        subscriptions=[(f"{base}/sensors", 1), (f"{base}/motor/status", 1),
                       (f"{base}/button", 1), (f"{base}/engine/response", 1),
                       (f"{base}/ui/event", 1)],
        handler=local_handler)

    def publish_ui(payload: dict):
        local_transport.publish(f"{base}/ui/command", payload, qos=1)
        hmi_bridge.send_command(payload)

    def on_engine_response(msg: dict):
        try:
            if msg.get("error"):
                raise SessionError(msg["error"])
            session.accept_external(msg["uci"], "engine")
        except (SessionError, ValueError) as exc:
            LOG.warning("Engine result rejected: %s", exc)

    outbound["engine"] = EngineClient(settings.board_id, local_transport.publish, on_engine_response)

    def play_engine():
        if session.mode != "engine":
            raise SessionError("Current mode is not engine")
        if session.board_color == ("white" if session.board.turn else "black"):
            raise SessionError("It is the human's turn")
        if session.pending:
            raise SessionError("Physical move already active")
        if os.getenv("MAGIC_USE_PC_ENGINE", "0") == "1":
            request_fen = session.board.fen()
            request_id = outbound["engine"].request(request_fen, 1200,
                                                      os.getenv("MAGIC_ENGINE_STRATEGY", "alphabeta"))
            def fallback_after_timeout():
                if not outbound["engine"].expire(request_id):
                    return
                LOG.warning("PC engine offline/timed out: falling back to Raspberry engine")
                try:
                    with session.lock:
                        if session.board.fen() != request_fen or session.pending or session.error:
                            return
                    local_move, _ = choose_move(request_fen, max_time_ms=500,
                                                strategy=os.getenv("MAGIC_ENGINE_STRATEGY", "alphabeta"))
                    if local_move:
                        session.accept_external(local_move, "engine-local-fallback")
                except (SessionError, ValueError) as exc:
                    LOG.warning("Engine fallback could not move safely: %s", exc)
            timer = Timer(3.0, fallback_after_timeout)
            timer.daemon = True
            timer.start()
            return {"status": "requested_pc_engine", "request_id": request_id}
        move, stats = choose_move(session.board.fen(), max_time_ms=500,
                                  strategy=os.getenv("MAGIC_ENGINE_STRATEGY", "alphabeta"))
        if move is None:
            return {"status": "game_over", "stats": stats}
        return session.accept_external(move, "engine")

    def remote_inbound(event):
        # Raise on failure so the adapter does not advance its received sequence.
        LOG.info("Remote move: %s", session.accept_remote_event(event))

    def on_azure_match_start(match_id: str, your_color: str, time_sec: int):
        session.set_board_color(your_color)
        publish_ui(
            {"event": "match_assigned", "match_id": match_id,
             "your_color": your_color, "time_sec": time_sec})

    def on_azure_game_over(event: dict):
        restore_result = session.on_game_ended(str(event.get("reason") or "game_over"))
        publish_ui({
            "event": "game_ended",
            "result": event.get("result"),
            "reason": event.get("reason"),
            "reset": restore_result,
            "reset_notice": "Graveyard restore scheduled if enabled; full reset requires explicit operator action",
        })

    def on_azure_opponent_move(uci_move: str):
        try:
            session.accept_external(uci_move, "azure_remote")
        except (SessionError, ValueError) as exc:
            LOG.warning("Azure opponent move rejected: %s", exc)
            return
        publish_ui(
            {"event": "move_update", "uci": uci_move,
             "turn": "white" if session.board.turn else "black"})

    azure_enabled = os.getenv("MAGIC_AZURE_ENABLED", "1") == "1"
    if azure_enabled:
        outbound["azure"] = AzureRemoteAdapter(
            settings.board_id, on_azure_match_start, on_azure_opponent_move,
            on_game_over=on_azure_game_over)

    remote_transport = None
    if session.mode == "remote" and outbound["azure"] is None:
        if not settings.remote_host:
            raise RuntimeError("Remote mode requires MAGIC_REMOTE_HOST (shared broker)")
        def remote_send(topic, data, qos, retain):
            remote_transport.publish(topic, data, qos=qos, retain=retain)
        remote = RemoteBoardAdapter(settings.board_id, settings.game_id, remote_send, remote_inbound,
                                    peer_id=settings.remote_peer_id, state_file=settings.remote_state_file,
                                    board_color=settings.board_color, protocol_version="2.1",
                                    on_game_start=lambda ev: LOG.info("Remote game_start received: %s", ev))
        remote_transport = MQTTTransport(host=settings.remote_host, port=settings.remote_port,
                                         client_id=f"magic-remote-{settings.board_id}",
                                         username=settings.remote_username, password=settings.remote_password,
                                         tls=settings.remote_tls, subscriptions=remote.subscriptions(),
                                         handler=remote.receive)
        outbound["remote"] = remote

    if session.mode == "lichess":
        def lichess_moves(all_moves):
            # Only consume the very next ply, not historical moves from a resumed stream.
            with session.lock:
                done = len(session.history)
                # An outbound move can be pending Lichess confirmation. A stream
                # that has fewer plies than the local game is merely behind.
                if all_moves[:min(done, len(all_moves))] != session.history[:min(done, len(all_moves))]:
                    session.error = "Lichess game history differs from local board; reconcile manually"
                    return
                fresh = all_moves[done:]
            if len(fresh) == 1:
                try:
                    session.accept_external(fresh[0], "lichess")
                except SessionError as exc:
                    LOG.warning("Lichess move not physically executable yet: %s", exc)
                    with session.lock:
                        session.error = "Lichess has an unapplied move; manual board sync required"
            elif len(fresh) > 1:
                with session.lock:
                    session.error = "Multiple unseen Lichess plies; manual board resync required"
        outbound["lichess"] = LichessAdapter(settings.lichess_token, settings.lichess_game_id, lichess_moves)

    try:
        local_transport.start()
        hmi_bridge.start()
        if outbound["azure"]:
            outbound["azure"].connect()
        if remote_transport:
            remote_transport.start()
        if outbound["remote"]:
            outbound["remote"].publish_game_start(session.board.fen())
        if outbound["lichess"]:
            outbound["lichess"].start()
        LOG.info("Magic Chess started; mode=%s board=%s", session.mode, settings.board_id)
        uvicorn.run(create_app(session, engine_action=play_engine, azure_adapter=outbound["azure"]),
                    host=settings.http_host, port=settings.http_port)
    finally:
        if outbound["lichess"]:
            outbound["lichess"].stop()
        hmi_bridge.stop()
        if outbound["azure"]:
            outbound["azure"].disconnect()
        if remote_transport:
            remote_transport.stop()
        if printer_worker is not None:
            printer_worker.stop()
        local_transport.stop()
        pool.shutdown(wait=False, cancel_futures=True)
        


if __name__ == "__main__":
    main()
