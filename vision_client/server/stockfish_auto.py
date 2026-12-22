"""Optional Uvicorn factory: preserve the existing server and request the engine's moves automatically."""
import logging
import threading
from contextlib import asynccontextmanager

LOG = logging.getLogger("uvicorn.error")


def request_if_due(core):
    # The existing endpoint also acquires this RLock and checks expected.
    # This serializes manual requests, automatic requests and board changes.
    with core.lock:
        s = core.status()
        if (core.switching or s.get("mode") != "engine" or s.get("local_turn", s.get("turn") == "white")
                or s.get("expected") or s.get("outcome") or s.get("fault") or s.get("sending") or s.get("action_busy")):
            return False
        result = core.engine_api()
        LOG.info("Stockfish automatico: %s", result.get("expected"))
        return True


def worker(core, stop):
    while not stop.wait(0.7):
        try:
            request_if_due(core)
        except Exception as exc:
            LOG.warning("Stockfish no disponible: %s. Reintento en 15 s; boton manual disponible.",
                        getattr(exc, "detail", str(exc)))
            if stop.wait(15):
                return


def create_app():
    import app as core
    from analysis_api import register_analysis
    register_analysis(core)
    original = core.app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            stop = threading.Event()
            th = threading.Thread(target=worker, args=(core, stop), daemon=True)
            th.start()
            LOG.info("Stockfish automatico activo SOLO en modo motor (ambos colores).")
            try:
                yield
            finally:
                stop.set()
                th.join(timeout=10)

    core.app.router.lifespan_context = lifespan
    return core.app
