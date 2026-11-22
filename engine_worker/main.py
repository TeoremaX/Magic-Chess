"""Run `python -m engine_worker.main` on optional PC, with broker reachable on Pi."""
import json
import logging
import os
import paho.mqtt.client as mqtt
from engine_core.engine import choose_move

logging.basicConfig(level=logging.INFO)
LOG = logging.getLogger(__name__)
BOARD_ID = os.getenv("MAGIC_BOARD_ID", "board_01")
ROOT = f"magic/{BOARD_ID}/engine"
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"engine-{BOARD_ID}")
if os.getenv("MAGIC_MQTT_USERNAME"):
    client.username_pw_set(os.getenv("MAGIC_MQTT_USERNAME"), os.getenv("MAGIC_MQTT_PASSWORD", ""))
if os.getenv("MAGIC_MQTT_TLS", "0") == "1":
    client.tls_set()


def on_connect(client, userdata, flags, rc, props):
    if not rc.is_failure:
        client.subscribe(f"{ROOT}/request", qos=1)


def on_message(client, userdata, msg):
    try:
        request = json.loads(msg.payload)
        if request.get("event_type") != "engine_request":
            return
        request_id = request["request_id"]
        move, stats = choose_move(request["fen"],
                                  max_time_ms=int(request.get("max_time_ms", 1000)),
                                  strategy=request.get("strategy", "alphabeta"))
        result = {"event_type": "engine_response", "request_id": request_id,
                  "uci": move, "stats": stats}
    except Exception as exc:
        LOG.exception("Engine request failed")
        result = {"event_type": "engine_response", "request_id": request.get("request_id", "") if 'request' in locals() else "", "error": str(exc)}
    client.publish(f"{ROOT}/response", json.dumps(result), qos=1)


client.on_connect = on_connect
client.on_message = on_message


def main():
    client.connect(os.getenv("MAGIC_MQTT_HOST", "127.0.0.1"),
                   int(os.getenv("MAGIC_MQTT_PORT", "1883")), keepalive=30)
    client.loop_forever()


if __name__ == "__main__":
    main()
