"""Environment-driven configuration; never commit real credentials."""
from dataclasses import dataclass
import os


def env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(int(default))).lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    board_id: str = os.getenv("MAGIC_BOARD_ID", "board_01")
    mode: str = os.getenv("MAGIC_MODE", "local")
    board_color: str = os.getenv("MAGIC_BOARD_COLOR", "white")
    game_id: str = os.getenv("MAGIC_GAME_ID", "demo_game")
    mqtt_host: str = os.getenv("MAGIC_MQTT_HOST", "127.0.0.1")
    mqtt_port: int = int(os.getenv("MAGIC_MQTT_PORT", "1883"))
    mqtt_username: str = os.getenv("MAGIC_MQTT_USERNAME", "")
    mqtt_password: str = os.getenv("MAGIC_MQTT_PASSWORD", "")
    mqtt_tls: bool = env_bool("MAGIC_MQTT_TLS", False)
    http_host: str = os.getenv("MAGIC_HTTP_HOST", "127.0.0.1")
    http_port: int = int(os.getenv("MAGIC_HTTP_PORT", "8000"))
    allow_offboard: bool = env_bool("MAGIC_ALLOW_OFFBOARD", False)
    lichess_token: str = os.getenv("MAGIC_LICHESS_TOKEN", "")
    lichess_game_id: str = os.getenv("MAGIC_LICHESS_GAME_ID", "")
    remote_host: str = os.getenv("MAGIC_REMOTE_HOST", "")
    remote_peer_id: str = os.getenv("MAGIC_REMOTE_PEER_ID", "")
    remote_state_file: str = os.getenv("MAGIC_REMOTE_STATE_FILE", "magic_chess_remote_state.json")
    remote_port: int = int(os.getenv("MAGIC_REMOTE_PORT", "8883"))
    remote_username: str = os.getenv("MAGIC_REMOTE_USERNAME", "")
    remote_password: str = os.getenv("MAGIC_REMOTE_PASSWORD", "")
    remote_tls: bool = env_bool("MAGIC_REMOTE_TLS", True)
    storage_file: str = os.getenv("MAGIC_STORAGE_FILE", "magic_chess_state.json")

    def __post_init__(self):
        if not self.board_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError("MAGIC_BOARD_ID must be alphanumeric with '_' or '-'")
        if self.mode not in {"local", "engine", "remote", "lichess"}:
            raise ValueError("MAGIC_MODE must be local|engine|remote|lichess")
        if self.board_color not in {"white", "black"}:
            raise ValueError("MAGIC_BOARD_COLOR must be white|black")
        if self.mode == "remote" and (not self.remote_peer_id or self.remote_peer_id == self.board_id):
            raise ValueError("Remote games require a distinct MAGIC_REMOTE_PEER_ID")
        if self.mode == "lichess" and not (self.lichess_token and self.lichess_game_id):
            raise ValueError("Lichess requires an access token and game ID")
