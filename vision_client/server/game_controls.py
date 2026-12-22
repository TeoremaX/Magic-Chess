"""One authoritative path for web and encoder controls. Never infer success from MQTT PUBACK."""
import requests,threading
from fastapi import Depends, HTTPException
from pydantic import BaseModel,Field
from azure_link import get_json
from server_config import base_url,https_verify

LABELS={'resign':'RENDIRSE','abort':'ABORTAR','cancel':'CANCELAR COLA','offer_draw':'OFRECER TABLAS',
        'accept_draw':'ACEPTAR TABLAS','decline_draw':'RECHAZAR TABLAS','cancel_draw':'RETIRAR TABLAS','agree_draw':'ACORDAR TABLAS'}
session_token=None
session_user=None
session_lock=threading.Lock()

def azure_post(path,payload):
    with session_lock: token=session_token
    headers={'Authorization':'Bearer '+token} if token else {}
    try:r=requests.post(base_url()+path,json=payload,headers=headers,timeout=(4,10),verify=https_verify(),allow_redirects=False)
    except requests.RequestException as e:raise HTTPException(503,'Azure inaccesible; comprueba el estado antes de repetir') from e
    if r.status_code in (401,403):raise HTTPException(403,'Inicia sesion con la cuenta propietaria del tablero en Ajustes de Azure')
    if not 200<=r.status_code<300:
        try:detail=r.json().get('detail','Solicitud rechazada')
        except ValueError:detail='Solicitud rechazada'
        raise HTTPException(409,f'Azure: {detail}')
    return r.json()

def options(s):
    if (s.get('robot') or {}).get('pending') or s.get('outcome') or s.get('external_finished') or s.get('sending') or s.get('switching') or s.get('action_busy'):return []
    mode=s.get('mode');match=s.get('match') or {};moves=s.get('moves') or []
    if mode=='azure' and not match.get('game'):return ['cancel']
    if mode=='local':return ['resign','agree_draw']
    if mode=='engine':return ['resign']
    if mode not in ('azure','lichess') or not match.get('game'):return []
    # Azure abort and resign use same endpoint; Lichess abort uses separate endpoint.
    control=['abort' if len(moves)<2 else 'resign']
    if len(moves)<2:return control
    who=match.get('draw_offer_by')
    own=match.get('board') if mode=='azure' else match.get('color')
    if who and who!=own:control.extend(['accept_draw','decline_draw'])
    elif who==own and who:control.extend(['cancel_draw'] if mode=='azure' else [])
    else:control.append('offer_draw')
    return control

class Action(BaseModel):
    action:str
    revision:int|None=None
    game:str|None=None
    mode:str|None=None
class AzureLogin(BaseModel):
    username:str=Field(min_length=1,max_length=64)
    password:str=Field(min_length=1,max_length=256)

def perform(core,action,origin=None):
    """Call with no lock. Network runs outside core.lock, but reset and another action cannot race."""
    with core.reset_lock:
        with core.lock:
            s=core.status()
            if origin and (s['revision'],s['mode'],(s['match'] or {}).get('game'))!=origin:
                raise HTTPException(409,'La partida ha cambiado, vuelve a seleccionar la accion')
            if action not in options(s):raise HTTPException(409,'Accion no disponible en este estado')
            mode=s['mode'];match=dict(s['match']);gid=match.get('game');alink=core.azure;llink=core.lichess
            core.action_busy=True
        try:
            if mode in ('local','engine'):
                with core.lock:
                    resigning_white=match.get('color','white')=='white' if mode=='engine' else core.board.turn
                    core.local_result='1/2-1/2' if action=='agree_draw' else '0-1' if resigning_white else '1-0'
                    core.expected=None;core.promotion=None;core.gate.clear();core.save()
                message='Partida finalizada'
            elif mode=='azure' and action=='cancel':
                with core.lock:core.switching=True
                try:
                    core.close_links()
                    azure_post('/api/lobby/leave',{'board_id':core.BOARD_ID})
                    lobby=get_json('/api/lobby')
                    own=next((x for x in lobby['boards'] if x.get('board_id')==core.BOARD_ID),{})
                    with core.lock:
                        if own.get('game_id') and own.get('status')=='in_game':
                            core.match['game']=own['game_id'];core.switching=False;core.open_link()
                            raise HTTPException(409,'Partida asignada durante la cancelacion; usa Abortar')
                        if core.BOARD_ID in lobby['queue']:raise HTTPException(409,'Sigues en la cola; verifica Azure')
                        core.azure_result='*';core.lichess_status='Cola cancelada';core.save()
                    message='Busqueda cancelada'
                finally:
                    with core.lock:core.switching=False
            elif mode=='azure':
                if not alink:raise HTTPException(409,'Cliente Azure no iniciado; reinicia el servidor local')
                paths={'abort':'resign','resign':'resign','offer_draw':'draw/offer','accept_draw':'draw/respond','decline_draw':'draw/respond','cancel_draw':'draw/respond'}
                payload={'board_id':core.BOARD_ID}
                if action in ('accept_draw','decline_draw','cancel_draw'):payload['accept']=action=='accept_draw'
                result=azure_post(f'/api/games/{gid}/{paths[action]}',payload)
                core.azure_receive(alink,result)
                message={'accepted':'Tablas aceptadas','declined':'Rival rechazo las tablas','pending':'Oferta de tablas enviada'}.get(result.get('draw_status'),'Azure confirmo la accion')
                if result.get('status')!='active':message=result.get('result_reason') or 'Partida finalizada'
            elif mode=='lichess':
                if not llink or not llink.online:raise HTTPException(409,'Enlace Lichess no conectado; espera el stream')
                llink.control(action)
                message='Lichess acepto la solicitud; esperando estado oficial'
            else:raise HTTPException(409,'Modo no compatible')
            with core.lock:core.action_feedback={'ok':True,'message':message}
            return {'ok':True,'message':message}
        except Exception as e:
            detail=str(getattr(e,'detail',str(e)))[:250]
            with core.lock:core.action_feedback={'ok':False,'message':detail}
            if isinstance(e,HTTPException):raise
            raise HTTPException(503,detail) from e
        finally:
            with core.lock:core.action_busy=False

def register(core):
    app=core.app;auth=[Depends(core.auth)]
    @app.post('/api/game/action',dependencies=auth)
    def action(req:Action):
        origin=(req.revision,req.mode,req.game) if req.revision is not None else None
        return perform(core,req.action,origin)
    @app.post('/api/azure/login',dependencies=auth)
    def azure_login(req:AzureLogin):
        # Password used only in this request, not stored; session token stays server-side in RAM.
        global session_token,session_user
        try:r=requests.post(base_url()+'/api/auth/login',json={'username':req.username,'password':req.password},timeout=(4,10),verify=https_verify(),allow_redirects=False)
        except requests.RequestException:raise HTTPException(503,'Azure inaccesible')
        if not 200<=r.status_code<300:raise HTTPException(401 if r.status_code==401 else 409,'Azure rechazo el inicio de sesion')
        data=r.json();user=data.get('user') or {};token=data.get('token')
        if not token:raise HTTPException(502,'Azure no devolvio sesion')
        with session_lock:session_token=token;session_user={'username':user.get('username') or req.username,'linked_boards':user.get('linked_boards') or []}
        return {'ok':True,'user':session_user}
    @app.get('/api/azure/session',dependencies=auth)
    def session():
        with session_lock:return {'user':session_user}

