"""Run `python -m server_python.main` on PC during development or on Pi.

Runtime dependencies: local Mosquitto, python-chess, paho-mqtt, FastAPI.
Remote integration enabled only by corresponding environment configuration.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import time
from threading import Lock
import uvicorn
from server_python.config import Settings
from server_python.session_manager import GameSession, SessionError
from server_python.mqtt_client import MQTTTransport
from server_python.remote_board_adapter import RemoteBoardAdapter
from server_python.lichess_adapter import LichessAdapter
from server_python.engine_client import EngineClient
from server_python.web_app import create_app
from engine_core.engine import choose_move

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOG = logging.getLogger(__name__)


def main():
    settings = Settings()
    if settings.http_host not in ("127.0.0.1", "localhost", "::1") and not os.getenv("MAGIC_ADMIN_TOKEN"):
        raise RuntimeError("Binding HTTP beyond loopback requires MAGIC_ADMIN_TOKEN")
    base = f"magic/{settings.board_id}"
    pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="magic-outbound")
    outbound = {"remote": None, "lichess": None, "engine": None}
    local_transport = None

    def send_motor(message: dict):
        local_transport.publish(f"{base}/motor/command", message, qos=1)

    def on_human_move(uci: str, event: dict):
        if session.mode == "remote" and outbound["remote"]:
            pool.submit(outbound["remote"].send, event)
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

    session = GameSession(settings, motor_publish=send_motor, on_human_move=on_human_move)

    def local_handler(topic: str, msg: dict):
        try:
            if topic == f"{base}/sensors":
                session.receive_sensors(msg)
            elif topic == f"{base}/motor/status":
                session.receive_motor_status(msg)
            elif topic == f"{base}/button" and msg.get("event_type") == "confirm":
                result = session.confirm_human()
                LOG.info("Physical confirmation: %s", result)
            elif topic == f"{base}/engine/response" and outbound["engine"]:
                outbound["engine"].receive(msg)
        except (SessionError, ValueError) as exc:
            LOG.warning("Rejected internal event: %s", exc)

    local_transport = MQTTTransport(
        host=settings.mqtt_host, port=settings.mqtt_port,
        client_id=f"magic-server-{settings.board_id}",
        username=settings.mqtt_username, password=settings.mqtt_password,
        tls=settings.mqtt_tls,
        subscriptions=[(f"{base}/sensors", 1), (f"{base}/motor/status", 1),
                       (f"{base}/button", 1), (f"{base}/engine/response", 1)],
        handler=local_handler)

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
        if settings.board_color == ("white" if session.board.turn else "black"):
            raise SessionError("It is the human's turn")
        if session.pending:
            raise SessionError("Physical move already active")
        if os.getenv("MAGIC_USE_PC_ENGINE", "0") == "1":
            request_id = outbound["engine"].request(session.board.fen(), 1200,
                                                      os.getenv("MAGIC_ENGINE_STRATEGY", "alphabeta"))
            return {"status": "requested_pc_engine", "request_id": request_id}
        move, stats = choose_move(session.board.fen(), max_time_ms=500,
                                  strategy=os.getenv("MAGIC_ENGINE_STRATEGY", "alphabeta"))
        if move is None:
            return {"status": "game_over", "stats": stats}
        return session.accept_external(move, "engine")

    def remote_inbound(event):
        # Raise on failure so the adapter does not advance its received sequence.
        LOG.info("Remote move: %s", session.accept_remote_event(event))

    remote_transport = None
    if session.mode == "remote":
        if not settings.remote_host:
            raise RuntimeError("Remote mode requires MAGIC_REMOTE_HOST (shared broker)")
        def remote_send(topic, data, qos, retain):
            remote_transport.publish(topic, data, qos=qos, retain=retain)
        remote = RemoteBoardAdapter(settings.board_id, settings.game_id, remote_send, remote_inbound)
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
        if remote_transport:
            remote_transport.start()
        if outbound["lichess"]:
            outbound["lichess"].start()
        LOG.info("Magic Chess started; mode=%s board=%s", session.mode, settings.board_id)
        uvicorn.run(create_app(session, engine_action=play_engine),
                    host=settings.http_host, port=settings.http_port)
    finally:
        if outbound["lichess"]:
            outbound["lichess"].stop()
        if remote_transport:
            remote_transport.stop()
        local_transport.stop()
        pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
