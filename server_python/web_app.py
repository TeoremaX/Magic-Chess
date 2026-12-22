"""Minimal opt-in local control interface for status/confirmation and recovery.

For access outside loopback, MAGIC_ADMIN_TOKEN is required; put HTTPS behind
an authenticated local reverse proxy rather than exposing HTTP to the Internet.
"""
from __future__ import annotations
import hmac
import os
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from server_python.session_manager import SessionError

HTML = '''<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Magic Chess</title><style>body{font:16px system-ui;max-width:760px;margin:36px auto;padding:16px;background:#111827;color:#e5e7eb}
button,input{font:inherit;padding:9px;margin:5px;background:#26334b;color:white;border:1px solid #57657a;border-radius:6px}
pre{white-space:pre-wrap;background:#1f2937;padding:18px;border-radius:10px}button:hover{background:#374151}</style></head>
<body><h1>Magic Chess</h1><p>El ESP32 realiza el movimiento; Python confirma la partida. Ninguna orden de motor se inicia aquí sin sensores sincronizados. En capturas manuales o por visión, coloca la pieza en el siguiente slot libre del cementerio que muestra el estado.</p>
<label>Token de administrador (obligatorio): <input type="password" id="token" autocomplete="off" placeholder="MAGIC_ADMIN_TOKEN"></label>
<p id="help">Busca el valor de <code>MAGIC_ADMIN_TOKEN</code> en tu archivo .env. No lo compartas. Introduce el token y pulsa «Actualizar estado».</p><div>
<button onclick="reload()">Actualizar estado</button><button disabled title="Fijar coordenadas manualmente en Klipper; G28 está deshabilitado">Homing automático deshabilitado</button><button onclick="confirmMove()">Confirmar jugada física</button>
<input id="uci" placeholder="UCI para ambigüedad: a7a8q"><button onclick="promotion()">Confirmar cambio de pieza coronada</button><button onclick="recover()">Confirmar recuperación manual</button><button onclick="clearGraveyard()">Reiniciar inventario del cementerio</button></div>
<button onclick="anchorA1()">Iniciar desde A1 (torre cogida)</button>
<button onclick="restoreGraveyard()">Devolver piezas del cementerio</button>
<button onclick="resetBoard()">Devolver piezas al inicio</button>
<pre id="out">Cargando...</pre><script>
async function api(url, method='GET', payload=null){let token=document.getElementById('token').value.trim();if(!token)throw Error('Introduce primero el token de administrador definido en .env.');let headers={'Content-Type':'application/json','X-Magic-Token':token};
let response=await fetch(url,{method,headers,body:payload?JSON.stringify(payload):null});let data=await response.json();if(!response.ok){if(response.status===401)throw Error('Token incorrecto. Comprueba MAGIC_ADMIN_TOKEN en .env y reinicia el servidor si lo has cambiado.');throw Error(JSON.stringify(data))}return data;}
async function show(f){try{document.getElementById('out').textContent=JSON.stringify(await f(),null,2)}catch(e){document.getElementById('out').textContent=e.message}}
function reload(){show(()=>api('/api/state'))}function confirmMove(){show(()=>api('/api/confirm','POST',{uci:document.getElementById('uci').value||null}))}
function promotion(){show(()=>api('/api/promotion/confirm','POST',{}))}
function recover(){show(()=>api('/api/recover','POST',{}))}
function anchorA1(){if(!window.confirm('Confirma que la horquilla está cogiendo la torre de A1 por el cuello. Se calcularán todas las casillas desde ahí, se soltará medio cuadrado y aparcará arriba en el centro/fondo.'))return;show(()=>api('/api/anchor/a1','POST',{release_and_park:true}))}
function restoreGraveyard(){if(!window.confirm('Confirma que quieres devolver del cementerio las piezas cuya casilla inicial esté libre.'))return;show(()=>api('/api/reset/graveyard','POST',{dry_run:false}))}
function resetBoard(){if(!window.confirm('Confirma que quieres devolver físicamente todas las piezas a la posición inicial.'))return;show(()=>api('/api/reset','POST',{physical:true}))}
function clearGraveyard(){if(!window.confirm('Confirma que retiraste las piezas capturadas y devolviste las ocho reservas a sus posiciones iniciales.'))return;show(()=>api('/api/cemetery/clear','POST',{confirm:true}))}</script></body></html>'''


class ConfirmRequest(BaseModel):
    uci: str | None = None


class ExternalMoveRequest(BaseModel):
    uci: str


class VoiceMoveRequest(BaseModel):
    uci: str


class VisionMoveRequest(BaseModel):
    uci: str
    before_fen: str


class VisionMoveConfirmationRequest(BaseModel):
    uci: str
    after_fen: str


class ClearGraveyardRequest(BaseModel):
    confirm: bool = False


class ResetRequest(BaseModel):
    physical: bool = False
    dry_run: bool = False


class AnchorA1Request(BaseModel):
    x_mm: float | None = None
    y_mm: float | None = None
    z_mm: float | None = None
    set_kinematic_position: bool = False
    release_and_park: bool = True


def create_app(session, engine_action=None, azure_adapter=None):
    app = FastAPI(title="Magic Chess", version="0.1.0")
    token = os.getenv("MAGIC_ADMIN_TOKEN", "")

    def check(x_magic_token: str | None):
        if not token or x_magic_token is None or not hmac.compare_digest(x_magic_token, token):
            raise HTTPException(status_code=401, detail="Invalid admin token")

    @app.get("/", response_class=HTMLResponse)
    def home():
        return HTML

    @app.get("/api/state")
    def state(x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        return session.status()

    @app.post("/api/confirm")
    def confirm(req: ConfirmRequest, x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.confirm_human(req.uci)
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/voice/move")
    def voice_move(req: VoiceMoveRequest, x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.accept_voice_move(req.uci)
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/vision/move")
    def vision_move(req: VisionMoveRequest, x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            # The legacy vision bridge uses this route for moves awaiting printer motion.
            return session.accept_external(
                req.uci, "vision_bridge", vision_before_fen=req.before_fen
            )
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/vision/local_move")
    def local_vision_move(req: VisionMoveRequest, x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.accept_vision_move(req.uci, req.before_fen)
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/vision/confirm")
    def vision_move_confirmed(
        req: VisionMoveConfirmationRequest,
        x_magic_token: str | None = Header(default=None),
    ):
        check(x_magic_token)
        try:
            session.confirm_vision_move(req.uci, req.after_fen)
            return {"status": "confirmed", "uci": req.uci}
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/home")
    def home_motors(x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.start_homing()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/anchor/a1")
    def anchor_a1(req: AnchorA1Request = AnchorA1Request(), x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.anchor_from_a1(
                req.x_mm,
                req.y_mm,
                req.z_mm,
                set_kinematic_position=req.set_kinematic_position,
                release_and_park=req.release_and_park,
            )
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/promotion/confirm")
    def confirm_promotion(x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.confirm_promotion_swap()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/recover")
    def recover(x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            session.clear_error_after_inspection()
            return session.status()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/reset")
    def reset(req: ResetRequest = ResetRequest(), x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            if req.physical:
                return session.reset_board(dry_run=req.dry_run)
            if req.dry_run:
                raise SessionError("dry_run requires physical=true")
            session.reset_new_game()
            return session.status()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/reset/physical")
    def reset_physical(req: ResetRequest = ResetRequest(), x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.reset_board(dry_run=req.dry_run)
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/reset/graveyard")
    def reset_graveyard(req: ResetRequest = ResetRequest(), x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        try:
            return session.restore_graveyard_pieces(dry_run=req.dry_run)
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/cemetery/clear")
    def clear_graveyard(req: ClearGraveyardRequest, x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        if not req.confirm:
            raise HTTPException(status_code=400, detail="Explicit graveyard-clear confirmation is required")
        try:
            session.clear_graveyard_after_inspection()
            return session.status()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/engine/play")
    def play_engine(x_magic_token: str | None = Header(default=None)):
        check(x_magic_token)
        if engine_action is None:
            raise HTTPException(status_code=503, detail="Engine unavailable")
        try:
            return engine_action()
        except (SessionError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    class ProfileRequest(BaseModel):
        player_name: str

    @app.get("/api/profile")
    def get_profile():
        from server_python.azure_adapter import load_player_name
        name = azure_adapter.player_name if azure_adapter else load_player_name(session.settings.board_id)
        return {
            "board_id": session.settings.board_id,
            "player_name": name,
            "online_status": azure_adapter.status if azure_adapter else "disabled",
            "match_id": azure_adapter.match_id if azure_adapter else None,
            "opponent_name": azure_adapter.opponent_name if azure_adapter else None,
        }

    @app.post("/api/profile")
    def set_profile(req: ProfileRequest):
        from server_python.azure_adapter import save_player_name
        try:
            name = azure_adapter.set_player_name(req.player_name) if azure_adapter else save_player_name(req.player_name)
            return {"ok": True, "board_id": session.settings.board_id, "player_name": name}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/lobby/find")
    def lobby_find():
        if azure_adapter is None:
            raise HTTPException(status_code=503, detail="Servidor central desactivado")
        with session.lock:
            if not session.history:
                session.mode = "remote"
        azure_adapter.find_match()
        return {"ok": True, "status": "searching", "player_name": azure_adapter.player_name}

    return app
