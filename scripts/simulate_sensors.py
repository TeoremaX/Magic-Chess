"""One-shot occupancy publisher for software-only MQTT integration testing.

Never run this while an actual ESP32 is connected to the same board topics.
The simulator produces only sensor observations, never motor commands.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import chess
import paho.mqtt.client as mqtt

from scripts._env import load_local_env
from server_python.config import Settings
from server_python.occupancy import occupied_squares


def board_from_storage(settings: Settings) -> chess.Board:
    board = chess.Board()
    path = Path(settings.storage_file)
    if not path.exists():
        return board
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("board_id", settings.board_id) != settings.board_id:
        raise ValueError("Saved state belongs to another board")
    if data.get("game_id", settings.game_id) != settings.game_id:
        raise ValueError("Saved state belongs to another game")
    if data.get("motion_in_flight"):
        raise RuntimeError("Incomplete physical motion detected; do not simulate over it")
    for uci in data.get("moves", []):
        board.push_uci(uci)
    return board


def make_sensor_snapshot(settings: Settings, board: chess.Board) -> dict:
    return {
        "event_type": "occupancy",
        "board_id": settings.board_id,
        "boot_id": "software-only-simulator",
        "sequence": int(time.time_ns() // 1_000_000),
        "occupied": sorted(occupied_squares(board)),
    }


def main():
    parser = argparse.ArgumentParser(description="Simulate a physical occupancy snapshot. NO hardware must be connected.")
    parser.add_argument("--software-only", action="store_true", required=True,
                        help="Acknowledge that no real ESP32 is connected to these topics")
    parser.add_argument("--move", metavar="UCI", help="Publish final occupancy AFTER a legal manual move (e.g. e2e4)")
    args = parser.parse_args()

    load_local_env()
    settings = Settings()
    if settings.mode != "local":
        parser.error("Simulator can only run with MAGIC_MODE=local")
    if not args.software_only:
        parser.error("--software-only must be provided")
    board = board_from_storage(settings)
    if args.move:
        try:
            board.push_uci(args.move)
        except (ValueError, chess.IllegalMoveError) as exc:
            parser.error(f"Invalid move from official position: {exc}")

    msg = make_sensor_snapshot(settings, board)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="magic-software-sensors")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    if settings.mqtt_tls:
        client.tls_set()
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=20)
    client.loop_start()
    try:
        info = client.publish(f"magic/{settings.board_id}/sensors", json.dumps(msg), qos=1, retain=False)
        info.wait_for_publish(timeout=5)
        if not info.is_published():
            raise RuntimeError("MQTT broker did not acknowledge the simulated snapshot")
    finally:
        client.disconnect()
        client.loop_stop()
    print(f"Published simulated occupancy for {settings.board_id}: {len(msg['occupied'])} occupied squares")
    if args.move:
        print(f"Now click 'Confirmar jugada física' in the local web UI to validate {args.move}.")
    else:
        print("Now click 'Actualizar estado' in the local web UI to check physical_sync.")


if __name__ == "__main__":
    main()
