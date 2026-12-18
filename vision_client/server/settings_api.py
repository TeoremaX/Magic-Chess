"""Loopback-only local settings. Secret values are write-only and changes require restart."""
import os, re, tempfile
from pathlib import Path
from dotenv import dotenv_values, set_key
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
import requests
from azure_link import get_json, configured
ENV=Path(__file__).with_name('.env')
FIELDS={
 'VISION_REMOTE_HOST':'158.158.16.159','VISION_REMOTE_USER':'board_01',
 'VISION_REMOTE_CA':'certs/ca.crt','VISION_LICHESS_USER':'',
 'VISION_PLAYER_NAME':'Teo','VISION_DISPLAY_BLE_ADDRESS':'','VISION_ENCODER_BLE_ADDRESS':'',
}
SECRETS=('VISION_REMOTE_PASSWORD','VISION_LICHESS_TOKEN')
class Settings(BaseModel):
    values:dict[str,str]=Field(default_factory=dict)
def register(core):
    app=core.app
    auth=[Depends(core.auth)]
    @app.get('/api/settings',dependencies=auth)
    def read():
        local=dotenv_values(ENV)
        return {'values':{k:local.get(k,os.getenv(k,v)) or '' for k,v in FIELDS.items()},
          'configured':{k:bool(local.get(k) or os.getenv(k)) for k in SECRETS},
          'board_id':core.BOARD_ID,'mqtt_port':8883,'tls':True}
    @app.post('/api/settings',dependencies=auth)
    def write(req:Settings):
        with core.reset_lock,core.lock:
            s=core.status()
            if s['sending'] or s['switching'] or (s['mode'] in ('azure','remote','lichess') and not s['outcome']):
                raise HTTPException(409,'Finaliza la partida online antes de cambiar configuracion')
            values=req.values
            if any(k not in FIELDS and k not in SECRETS for k in values):raise HTTPException(400,'Ajuste no permitido')
            for k,v in values.items():
                if len(v)>512 or any(c in v for c in '\n\r\x00') or '${' in v:raise HTTPException(400,'Valor no valido')
            if 'VISION_REMOTE_USER' in values and values['VISION_REMOTE_USER']!=core.BOARD_ID:raise HTTPException(400,'Usuario MQTT debe coincidir con ID de tablero')
            if 'VISION_REMOTE_HOST' in values and not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',values['VISION_REMOTE_HOST']):raise HTTPException(400,'Host MQTT no valido')
            fd,name=tempfile.mkstemp(prefix='.env.',dir=ENV.parent);os.close(fd);tmp=Path(name)
            try:
                if ENV.exists():tmp.write_bytes(ENV.read_bytes())
                for k,v in values.items():
                    if k in SECRETS and not v:continue
                    set_key(str(tmp),k,v,quote_mode='always')
                os.replace(tmp,ENV)
            finally:tmp.unlink(missing_ok=True)
        return {'ok':True,'restart_required':True}
    @app.get('/api/azure/health',dependencies=auth)
    def azure_health():
        try:
            d=get_json('/api/health')
            return {'ok':d.get('status')=='ok','mqtt_connected':d.get('mqtt_connected'),'stockfish_available':d.get('stockfish_available')}
        except requests.RequestException:raise HTTPException(503,'No se pudo consultar Azure por HTTPS')
    @app.get('/api/lichess/games',dependencies=auth)
    def lichess_games():
        token=os.getenv('VISION_LICHESS_TOKEN','')
        if not token:raise HTTPException(400,'Configura token Lichess y reinicia')
        try:
            r=requests.get('https://lichess.org/api/account/playing',headers={'Authorization':'Bearer '+token},timeout=10)
            r.raise_for_status()
            return {'games':[{'id':g['gameId'],'color':g['color'],'opponent':g.get('opponent',{}).get('username','Rival'),'variant':g.get('variant',{}).get('key','')} for g in r.json().get('nowPlaying',[]) if g.get('variant',{}).get('key')=='standard' and g.get('gameId') and g.get('color') in ('white','black')]}
        except requests.RequestException:raise HTTPException(503,'Lichess no disponible o token incorrecto')
