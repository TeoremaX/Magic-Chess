"""Puente bidireccional USB Serial (115200 bps) entre el nRF52840 (pantalla/encoder) y GameSession."""
from __future__ import annotations
import json
import logging
import threading
import time
from typing import Callable, Optional

try:
    import serial
except ImportError:
    serial = None

LOG = logging.getLogger(__name__)


class SerialHMIBridge:
    """Lee eventos JSON del nRF52840 por USB y le envía comandos de interfaz."""

    def __init__(self, port: str, baud: int, on_ui_event: Callable[[dict], None]):
        self.port = port
        self.baud = baud
        self.on_ui_event = on_ui_event
        self._ser: Optional[serial.Serial] = None
        self._write_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if not self.port:
            return
        if serial is None:
            LOG.warning("pyserial no disponible; puente HMI serie desactivado")
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._read_loop, name="nrf52840-hmi", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._write_lock:
            if self._ser and self._ser.is_open:
                self._ser.close()

    def send_command(self, payload: dict) -> None:
        """Envía un comando JSON (turno, color asignado, coronación) al nRF52840."""
        line = json.dumps(payload, separators=(",", ":")) + "\n"
        with self._write_lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.write(line.encode("utf-8"))
                except Exception as exc:
                    LOG.warning("Error escribiendo al nRF52840: %s", exc)

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._ser is None or not self._ser.is_open:
                    self._ser = serial.Serial(self.port, self.baud, timeout=0.5)
                    LOG.info("Pantalla nRF52840 conectada en %s", self.port)

                raw = self._ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw or not raw.startswith("{"):
                    continue
                msg = json.loads(raw)
                if isinstance(msg, dict) and "event" in msg:
                    self.on_ui_event(msg)
            except json.JSONDecodeError:
                continue
            except Exception as exc:
                LOG.warning("Reconectando nRF52840 (%s): %s", self.port, exc)
                with self._write_lock:
                    if self._ser:
                        try:
                            self._ser.close()
                        except Exception:
                            pass
                        self._ser = None
                time.sleep(2.0)