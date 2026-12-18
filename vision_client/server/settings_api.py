"""Loopback-only local settings. Secret values are write-only and changes require restart."""
import os, re, tempfile, socket, ssl
from pathlib import Path
from dotenv import dotenv_values, set_key
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
import requests
from azure_link import get_json
from server_config import DEFAULTS,profile,certificate
ENV=Path(__file__).with_name('.env')
FIELDS={**DEFAULTS,
 'VISION_REMOTE_USER':'board_01',
 'VISION_LICHESS_USER':'','VISION_PLAYER_NAME':'Teo',
 'VISION_DISPLAY_BLE_ADDRESS':'','VISION_ENCODER_BLE_ADDRESS':'','VISION_VOICE_BLE_ADDRESS':'',
}
SECRETS=('VISION_REMOTE_PASSWORD','VISION_LICHESS_TOKEN')
class Settings(BaseModel):
    values:dict[str,str]=Field(default_factory=dict)
def settings_values(local):
    return {k:local.get(k,os.getenv(k,v)) or '' for k,v in FIELDS.items()}
def validate_settings(values,current,board):
    if any(k not in FIELDS and k not in SECRETS for k in values):raise ValueError('Ajuste no permitido')
    for k,v in values.items():
        if len(v)>512 or any(c in v for c in '\n\r\x00') or '${' in v:raise ValueError('Valor no valido')
    merged={**current,**{k:v for k,v in values.items() if k in FIELDS}}
    if merged['VISION_REMOTE_USER']!=board:raise ValueError('Usuario MQTT debe coincidir con ID de tablero')
    p=profile(merged)
    broker_changed=any(p[k]!=current.get(k) for k in ('VISION_REMOTE_HOST','VISION_REMOTE_PORT','VISION_REMOTE_CA'))
    return p,broker_changed
def test_profile(p):
    """No passwords, no publish, no game changes. Check the exact proposed endpoint."""
    out={'https_ok':False,'mqtt_tls_ok':False,'https_error':'','mqtt_error':''}
    try:
        r=requests.get(p['VISION_REMOTE_HTTPS_URL']+'/api/health',timeout=(3,5),
                       verify=certificate(p['VISION_REMOTE_HTTPS_CA'],optional=True),allow_redirects=False)
        if r.status_code!=200:raise ValueError('HTTP '+str(r.status_code))
        data=r.json()
        out['https_ok']=data.get('status')=='ok'
        if not out['https_ok']:out['https_error']='API no compatible o sin estado ok'
        out['broker_reported']=data.get('mqtt_connected')
    except (requests.RequestException,ValueError,OSError) as exc:out['https_error']=type(exc).__name__+': '+str(exc)[:150]
    try:
        host=p['VISION_REMOTE_HOST'];ctx=ssl.create_default_context(cafile=certificate(p['VISION_REMOTE_CA']))
        with socket.create_connection((host,int(p['VISION_REMOTE_PORT'])),timeout=4) as raw:
            with ctx.wrap_socket(raw,server_hostname=host):out['mqtt_tls_ok']=True
    except (OSError,ValueError) as exc:out['mqtt_error']=type(exc).__name__+': '+str(exc)[:150]
    return out
def register(core):
    app=core.app
    auth=[Depends(core.auth)]
    @app.get('/api/settings',dependencies=auth)
    def read():
        local=dotenv_values(ENV)
        return {'values':settings_values(local),'active':settings_values({}),
          'configured':{k:bool(local.get(k) or os.getenv(k)) for k in SECRETS},
          'board_id':core.BOARD_ID,'mqtt_port':int(os.getenv('VISION_REMOTE_PORT','8883')),'tls':True}
    @app.post('/api/settings',dependencies=auth)
    def write(req:Settings):
        with core.reset_lock,core.lock:
            s=core.status()
            if s['sending'] or s['switching'] or s.get('action_busy') or (s['mode'] in ('azure','remote','lichess') and not s['outcome']):
                raise HTTPException(409,'Finaliza la partida online antes de cambiar configuracion')
            values=dict(req.values);local=dotenv_values(ENV);current=settings_values(local)
            try:p,changed=validate_settings(values,current,core.BOARD_ID)
            except ValueError as exc:raise HTTPException(400,str(exc))
            if s['mode'] in ('azure','remote','lichess') and any(p[k]!=current.get(k) for k in DEFAULTS):
                raise HTTPException(409,'Finaliza la partida y cambia a Dos jugadores antes de cambiar de servidor')
            if changed and not values.get('VISION_REMOTE_PASSWORD'):
                raise HTTPException(400,'Si cambias el broker, introduce expresamente la contraseña de ese servidor')
            for k,v in p.items():
                if k in values:values[k]=v
            fd,name=tempfile.mkstemp(prefix='.env.',dir=ENV.parent);os.close(fd);tmp=Path(name)
            try:
                if ENV.exists():tmp.write_bytes(ENV.read_bytes())
                for k,v in values.items():
                    if k in SECRETS and not v:continue
                    set_key(str(tmp),k,v,quote_mode='always')
                os.replace(tmp,ENV)
            finally:tmp.unlink(missing_ok=True)
        return {'ok':True,'restart_required':True}
    @app.post('/api/settings/check',dependencies=auth)
    def check(req:Settings):
        try:p,_=validate_settings(req.values,settings_values(dotenv_values(ENV)),core.BOARD_ID)
        except ValueError as exc:raise HTTPException(400,str(exc))
        return test_profile(p)
    @app.get('/api/azure/health',dependencies=auth)
    def azure_health():
        try:
            d=get_json('/api/health')
            return {'ok':d.get('status')=='ok','mqtt_connected':d.get('mqtt_connected'),'stockfish_available':d.get('stockfish_available')}
        except (requests.RequestException,ValueError,OSError):raise HTTPException(503,'No se pudo consultar el servidor por HTTPS')
    @app.get('/api/lichess/games',dependencies=auth)
    def lichess_games():
        token=os.getenv('VISION_LICHESS_TOKEN','')
        if not token:raise HTTPException(400,'Configura token Lichess y reinicia')
        try:
            r=requests.get('https://lichess.org/api/account/playing',headers={'Authorization':'Bearer '+token},timeout=10)
            r.raise_for_status()
            return {'games':[{'id':g['gameId'],'color':g['color'],'opponent':g.get('opponent',{}).get('username','Rival'),'variant':g.get('variant',{}).get('key','')} for g in r.json().get('nowPlaying',[]) if g.get('variant',{}).get('key')=='standard' and g.get('gameId') and g.get('color') in ('white','black')]}
        except requests.RequestException:raise HTTPException(503,'Lichess no disponible o token incorrecto')
