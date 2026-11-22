"""Optional PC engine request/reply with correlation and timeouts."""
from __future__ import annotations
from threading import Lock
import uuid


class EngineClient:
    def __init__(self, board_id: str, publish, reply_handler):
        self.board_id = board_id
        self.publish = publish
        self.reply_handler = reply_handler
        self.pending_id: str | None = None
        self._lock = Lock()

    def request(self, fen: str, max_time_ms: int = 1000, strategy: str = "alphabeta") -> str:
        with self._lock:
            if self.pending_id is not None:
                raise RuntimeError("Engine request already running")
            request_id = uuid.uuid4().hex
            self.pending_id = request_id
        self.publish(f"magic/{self.board_id}/engine/request", {
            "event_type": "engine_request", "request_id": request_id,
            "fen": fen, "max_time_ms": max_time_ms, "strategy": strategy}, 1, False)
        return request_id

    def expire(self, request_id: str) -> bool:
        """Return true only if this request is still pending; late replies are ignored."""
        with self._lock:
            if request_id != self.pending_id:
                return False
            self.pending_id = None
            return True

    def receive(self, message: dict):
        if message.get("event_type") != "engine_response":
            return
        with self._lock:
            if message.get("request_id") != self.pending_id:
                return
            self.pending_id = None
        self.reply_handler(message)
