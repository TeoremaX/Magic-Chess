"""Tiny .env loader to simplify development in VS Code without extra packages.

Does not interpret shell expressions or expand variables. Never log secrets.
"""
from pathlib import Path
import os


def load_local_env(path: str = ".env", *, override: bool = False) -> None:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError("Copy .env.example to .env and configure it first")
    for line in source.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError("Malformed .env assignment")
        name, value = line.split("=", 1)
        name = name.strip()
        if not name.isidentifier():
            raise ValueError("Malformed .env variable name")
        value = value.strip().strip('"').strip("'")
        if override or name not in os.environ:
            os.environ[name] = value
