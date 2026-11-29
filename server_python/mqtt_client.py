from server_python.printer_driver import PrinterMotorWorker
"""Threaded MQTT transport for local telemetry and commands (Paho v2)."""
from __future__ import annotations
import json
import logging
from queue import Queue, Full
from threading import Thread
import paho.mqtt.client as mqtt

LOG = logging.getLogger(__name__)


class MQTTTransport:
    def __init__(self, *, host, port, client_id, username="", password="", tls=False,
                 subscriptions=(), handler=None):
        self.host = host; self.port = port
        self.subscriptions = subscriptions; self.handler = handler
        self.events: Queue = Queue(maxsize=256)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
                                  protocol=mqtt.MQTTv311)
        if username:
            self.client.username_pw_set(username, password)
        if tls:
            self.client.tls_set()  # Certificate verification is enabled by default.
        self.client.on_connect = self._connected
        self.client.on_message = self._received
        self.worker = Thread(target=self._dispatch, daemon=True)

    def _connected(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.error("MQTT connection rejected: %s", reason_code)
            return
        for topic, qos in self.subscriptions:
            client.subscribe(topic, qos=qos)
        LOG.info("MQTT connected to %s:%d", self.host, self.port)

    def _received(self, client, userdata, msg):
        try:
            value = json.loads(msg.payload.decode("utf-8"))
            self.events.put_nowait((msg.topic, value))
        except (ValueError, UnicodeError, Full):
            LOG.warning("Rejected malformed or overflowing MQTT message at %s", msg.topic)

    def _dispatch(self):
        while True:
            topic, value = self.events.get()
            try:
                if self.handler:
                    self.handler(topic, value)
            except Exception:
                LOG.exception("MQTT handler failed at %s", topic)
            finally:
                self.events.task_done()

    def start(self):
        self.worker.start()
        self.client.connect(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def publish(self, topic: str, data: dict, qos: int = 1, retain: bool = False):
        payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True)
        result = self.client.publish(topic, payload, qos=qos, retain=retain)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT publish failed: rc={result.rc} topic={topic}")
        return result

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()
