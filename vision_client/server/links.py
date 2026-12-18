"""Network adapters. Callbacks do not issue hardware commands."""
import json, os, logging, threading, time
LOG=logging.getLogger('vision.links')

class RemoteLink:
    def __init__(self,game,board,peer,receive,changed):
        import paho.mqtt.client as mqtt
        from interop import topic
        self.online=False; self.subscribed=False
        self.client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=f'mcv-{game}-{board}',clean_session=False,protocol=mqtt.MQTTv311)
        self.changed=changed
        host=os.environ['VISION_REMOTE_HOST']; tls=os.getenv('VISION_REMOTE_TLS','1')=='1'
        if not tls and host not in ('127.0.0.1','localhost'): raise ValueError('TLS obligatorio fuera de prueba loopback')
        user=os.getenv('VISION_REMOTE_USER',''); password=os.getenv('VISION_REMOTE_PASSWORD','')
        if tls and (not user or not password): raise ValueError('Broker central requiere usuario y contrasena')
        if user: self.client.username_pw_set(user,password)
        if tls: self.client.tls_set(ca_certs=os.getenv('VISION_REMOTE_CA') or None)
        self.client.on_connect=self._connect; self.client.on_disconnect=self._disconnect
        self.client.on_subscribe=self._subscribed
        self.client.on_message=lambda c,u,m: receive(m.topic,m.payload,m.retain)
        self.subscription=topic(game,peer,'+')
        self.client.connect_async(host,int(os.getenv('VISION_REMOTE_PORT','8883')),30)
        self.client.loop_start()
    def _connect(self,c,u,f,rc,p):
        self.online=not rc.is_failure; self.subscribed=False
        if self.online: c.subscribe(self.subscription,qos=1)
    def _subscribed(self,c,u,mid,reasons,p):
        self.subscribed=self.online and bool(reasons) and all(not r.is_failure for r in reasons); self.changed()
    def _disconnect(self,c,u,f,rc,p): self.online=self.subscribed=False
    def send(self,t,p):
        if not self.subscribed: return False
        info=self.client.publish(t,json.dumps(p,separators=(',',':')),qos=1,retain=False)
        if info.rc: return False
        try: info.wait_for_publish(timeout=5); return info.is_published()
        except (ValueError,RuntimeError): return False
    def stop(self): self.client.disconnect(); self.client.loop_stop()

class LichessLink:
    def __init__(self,game,token,user,color,receive,changed):
        import requests
        self.requests=requests; self.game=game; self.token=token; self.user=user.lower(); self.color=color
        self.receive=receive; self.changed=changed; self.online=False; self.full=False; self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.listen,daemon=True); self.thread.start()
    def listen(self):
        headers={'Authorization':'Bearer '+self.token,'Accept':'application/x-ndjson'}
        while not self.stop_event.is_set():
            try:
                self.full=False
                with self.requests.get(f'https://lichess.org/api/board/game/stream/{self.game}',headers=headers,stream=True,timeout=(10,60)) as response:
                    response.raise_for_status()
                    for raw in response.iter_lines():
                        if self.stop_event.is_set(): return
                        if not raw: continue
                        e=json.loads(raw); typ=e.get('type')
                        if typ=='gameFull':
                            if e.get('variant',{}).get('key')!='standard' or e.get('initialFen') not in ('startpos',None,'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'): raise ValueError('Solo partidas estandar desde inicio')
                            if e.get(self.color,{}).get('id','').lower()!=self.user: raise ValueError('Usuario/color Lichess no coincide')
                            self.full=True; state=e.get('state',{})
                        elif typ=='gameState' and self.full: state=e
                        else: continue
                        self.online=True; self.receive(state.get('moves','').split(),state.get('status','started'),state.get('winner'),'white' if state.get('wdraw') else 'black' if state.get('bdraw') else None)
            except Exception as e:
                LOG.warning('Lichess stream: %s',type(e).__name__); self.changed(str(e) if isinstance(e,ValueError) else 'Stream Lichess desconectado')
            finally: self.online=False
            self.stop_event.wait(5)
    def submit(self,uci):
        r=self.requests.post(f'https://lichess.org/api/board/game/{self.game}/move/{uci}',headers={'Authorization':'Bearer '+self.token},timeout=12)
        r.raise_for_status()
        if not r.json().get('ok'): raise ValueError('Lichess no confirmo envio')
    def control(self,action):
        path={'abort':'abort','resign':'resign','offer_draw':'draw/yes','accept_draw':'draw/yes','decline_draw':'draw/no'}[action]
        r=self.requests.post(f'https://lichess.org/api/board/game/{self.game}/{path}',headers={'Authorization':'Bearer '+self.token},timeout=12)
        if not r.ok:
            from fastapi import HTTPException
            raise HTTPException(409,f'Lichess rechazo la accion (HTTP {r.status_code})')
        if not r.json().get('ok'):
            from fastapi import HTTPException
            raise HTTPException(409,'Lichess no confirmo la accion')
    def stop(self): self.stop_event.set()
