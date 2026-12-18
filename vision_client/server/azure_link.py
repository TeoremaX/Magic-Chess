"""Azure MQTT commands, HTTPS authoritative snapshots. PUBACK is not move acceptance."""
import json, os, ssl, threading, time, uuid, logging
from pathlib import Path
import requests
import paho.mqtt.client as mqtt
from interop import identifier
LOG=logging.getLogger('vision.azure')
from server_config import base_url,https_verify,profile,certificate
BOT_LEVELS=('random','easy','medium','hard','sf_1000','sf_1400','sf_1600','sf_1800','sf_2200','sf_max')

def configured(board):
    p=profile(check_certs=True);host=p['VISION_REMOTE_HOST'];port=int(p['VISION_REMOTE_PORT']);ca=Path(certificate(p['VISION_REMOTE_CA']))
    user=os.getenv('VISION_REMOTE_USER',board)
    pw=os.getenv('VISION_REMOTE_PASSWORD','')
    if not pw or user!=board or not ca.is_file() or os.getenv('VISION_REMOTE_TLS','1')!='1':
        raise ValueError('Configura usuario propio, contrasena y CA TLS en Ajustes')
    return host,port,ca,user,pw

def get_json(path):
    r=requests.get(base_url()+path,timeout=(4,6),verify=https_verify(),allow_redirects=False)
    if not 200<=r.status_code<300:raise requests.HTTPError('Servidor HTTPS: HTTP '+str(r.status_code))
    return r.json()

def assignment(game,board):
    gid=identifier(game['game_id'])
    if game['white_board_id']==board: color='white';other='black'
    elif game['black_board_id']==board: color='black';other='white'
    else: raise ValueError('Azure devolvio una partida de otro tablero')
    return dict(game=gid,color=color,peer=game[other+'_board_id'],opponent=game[other+'_name'])

class AzureLink:
    def __init__(self,board,match,receive):
        host,port,ca,user,pw=configured(board)
        self.board=board;self.match=dict(match);self.receive=receive;self.game=match.get('game','')
        self.assigned_hint=None;self.ready=False;self.last_http=0;self.stopped=threading.Event();self.wake=threading.Event();self.requested=False
        self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='vision-'+board+'-'+uuid.uuid4().hex[:8])
        self.client.username_pw_set(user,pw)
        self.client.tls_set_context(ssl.create_default_context(cafile=str(ca)))
        self.client.on_connect=self._connect;self.client.on_subscribe=self._sub;self.client.on_disconnect=self._disconnect
        self.client.on_message=self._message
        self.client.connect_async(host,port,30)
        self.thread=threading.Thread(target=self._run,daemon=True)
    @property
    def online(self):return self.ready and time.monotonic()-self.last_http<12
    def start(self):
        self.client.loop_start();self.thread.start()
    def _connect(self,c,u,f,rc,p):
        self.ready=False
        if not rc.is_failure:
            c.subscribe([(f'magic/v2/board/{self.board}/match_start',1),('magic/v2/games/+/moves/#',1),('magic/v2/games/+/events',1)])
    def _sub(self,c,u,mid,reasons,p):
        self.ready=bool(reasons) and all(not r.is_failure for r in reasons);self.wake.set()
    def _disconnect(self,c,u,f,rc,p):self.ready=False
    def _message(self,c,u,m):
        if m.retain:return
        if m.topic==f'magic/v2/board/{self.board}/match_start':
            # Topic only wakes polling; the lobby/game HTTPS response is authoritative.
            try:
                payload=json.loads(m.payload)
                if payload.get('event_type')=='match_assigned':self.assigned_hint=identifier(payload['game_id'])
            except (KeyError,ValueError,TypeError):pass
            self.wake.set();return
        parts=m.topic.split('/')
        if len(parts)>=5 and parts[3]==self.game:
            if parts[4]=='moves' and len(parts)>5 and parts[5]==self.board:return
            self.wake.set()
    def publish(self,topic,payload):
        if not self.ready:return False
        info=self.client.publish(topic,json.dumps(payload,separators=(',',':')),qos=1,retain=False)
        if info.rc:return False
        try:info.wait_for_publish(timeout=4);return info.is_published()
        except (RuntimeError,ValueError):return False
    def _run(self):
        while not self.stopped.is_set():
            try:
                if self.game:
                    game=get_json('/api/games/'+identifier(self.game))
                    self.last_http=time.monotonic()
                    if not self.stopped.is_set():self.receive(self,game)
                else:
                    lobby=get_json('/api/lobby');self.last_http=time.monotonic()
                    own=next((x for x in lobby['boards'] if x.get('board_id')==self.board),{})
                    gid=own.get('game_id') if own.get('status')=='in_game' else self.assigned_hint
                    if gid:
                        game=get_json('/api/games/'+identifier(gid))
                        assignment(game,self.board)
                        self.game=gid
                        if not self.stopped.is_set():self.receive(self,game)
                    elif self.ready and not self.requested and not self.stopped.is_set():
                        self.requested=True
                        if self.board not in lobby['queue']:
                            payload=dict(board_id=self.board,player_name=self.match['player_name'],time_control_sec=self.match['time_control_sec'])
                            kind=self.match['kind']
                            if kind=='bot':payload.update(bot_level=self.match['bot_level'],color=self.match['color'])
                            if not self.publish('magic/v2/lobby/'+('bot' if kind=='bot' else 'join'),payload):
                                LOG.warning('Solicitud de partida incierta; comprueba el lobby')
            except Exception as e:
                LOG.warning('Azure: %s',type(e).__name__)
            self.wake.wait(1.7);self.wake.clear()
    def stop(self):
        self.stopped.set();self.wake.set();self.client.disconnect();self.client.loop_stop()
        # Do not publish presence offline: server would erase active game binding.
        if self.thread.is_alive():self.thread.join(timeout=12)
