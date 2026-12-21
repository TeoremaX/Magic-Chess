"""Opt-in app factory, compatible with the original on-disk server.
Start instead of stockfish_auto:create_app; does not modify app.py."""
import asyncio,json,logging,os,threading
from contextlib import asynccontextmanager
from fastapi import Depends, HTTPException
from pydantic import BaseModel
from hybrid_voice import HybridVoice
from hardware_menu import Menu,signature,block_reason
from promotion import NAMES
from game_controls import perform,options
from ble_protocol import live_input
LOG=logging.getLogger('vision.menu')

def run_reset(core,menu,request,origin):
    try:
        # Same lock and reset function as the existing authenticated web endpoint.
        with core.reset_lock:
            with core.lock:
                s=core.status()
                if signature(s)!=origin or core.switching or block_reason(s):
                    raise ValueError('Partida ha cambiado')
            core.do_reset(core.Reset(**request))
        with core.lock:
            menu.close();core.page=0
        LOG.info('Nueva partida desde el menu: %s',request['mode'])
    except Exception as exc:
        # Do not expose configuration or tokens on screen.
        LOG.warning('Menu: reinicio rechazado (%s): %s',type(exc).__name__,str(getattr(exc,'detail',str(exc)))[:150])
        with core.lock:
            menu.fail('Revisa ID y configuracion')
            menu.origin=signature(core.status())

def run_game_action(core,menu,action,origin):
    try:
        perform(core,action,origin)
        with core.lock:menu.close();core.page=0
    except Exception as exc:
        with core.lock:
            menu.fail(str(getattr(exc,'detail',exc)))
            menu.origin=signature(core.status())

def handle(core,menu,d):
    if not isinstance(d,dict) or d.get('board_id')!=core.BOARD_ID or not isinstance(d.get('id'),str) or not d['id']:return
    if not live_input(d):return
    typ,delta=d.get('event_type'),d.get('delta')
    if (typ,delta) not in (('confirm',0),('rotate',1),('rotate',-1)):return
    task=None;target=None
    with core.lock:
        if d['id'] in core.seen_ids:return
        core.seen_ids.append(d['id'])
        core.encoder_last={'type':typ,'delta':delta,'id':d['id']}
        voice=getattr(core,'voice_controller',None)
        was_active=bool(voice and voice.active)
        s=core.status()
        if core.switching or getattr(core,"action_busy",False):return
        if ((s.get("robot") or {}).get("pending") or {}).get("phase") in ("home","moving","complete"):return
        if was_active:
            if voice.active and voice.encoder(typ,delta):
                core.confirm_with_feedback('encoder')
            return
        promo=s.get('promotion')
        if promo and not (voice and voice.manual):
            if menu.phase!='closed':menu.close()
            if promo['fixed']:
                if typ=='confirm' and not s.get('expected'):core.confirm_with_feedback('encoder')
                return
            options=promo['options'];selected=promo.get('selected')
            if typ=='rotate':
                idx=options.index(selected) if selected else (-1 if delta==1 else 0)
                core.choose_promotion(options[(idx+delta)%len(options)],promo['revision'])
            elif not selected:core.choose_promotion(options[0],promo['revision'])
            elif s['ready']:core.confirm_with_feedback('encoder')
            return
        action,data=menu.event(typ,delta,s)
        if action=='confirm':
            if s.get('expected') and ((s.get('robot') or {}).get('automatic_rival') or not (voice and voice.manual)):return
            if voice and (voice.manual or voice.mode=='auto' and not s.get('ready')) and not voice.start_reason():
                voice.start();return
            if hasattr(core,'confirm_with_feedback'):core.confirm_with_feedback('encoder')
            else:core.confirm()
        elif action=='page':core.page=data
        elif action=='reset':task=data;target=run_reset
        elif action=='game_action':task=data;target=run_game_action
    if task:threading.Thread(target=target,args=(core,menu,*task),daemon=True).start()

def start_mqtt(core,menu):
    if os.getenv('VISION_MQTT_ENABLED','0')!='1':return
    import paho.mqtt.client as mqtt
    def connected(c,u,f,rc,p):
        core.mqtt_online=not rc.is_failure
        if core.mqtt_online:c.subscribe(core.TOPIC,qos=1)
    def disconnected(c,u,f,rc,p):core.mqtt_online=False
    def received(c,u,msg):
        if msg.retain:return
        try:handle(core,menu,json.loads(msg.payload))
        except Exception as e:LOG.info('Encoder: %s',type(e).__name__)
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=f'magic-vision-local-{core.BOARD_ID}')
    if os.getenv('VISION_MQTT_USER'): c.username_pw_set(os.getenv('VISION_MQTT_USER'),os.getenv('VISION_MQTT_PASSWORD',''))
    c.on_connect=connected;c.on_disconnect=disconnected;c.on_message=received
    c.connect_async(os.getenv('VISION_MQTT_HOST','127.0.0.1'),int(os.getenv('VISION_MQTT_PORT','1883')),30)
    core.mqtt_client=c;c.loop_start()

def create_app():
    import app as core
    from stockfish_auto import create_app as stable_factory
    for name in ('do_reset','reset_lock','status','mqtt_start','seen_ids'):
        if not hasattr(core,name):raise RuntimeError('Version de app.py no compatible: '+name)
    app=stable_factory()
    from settings_api import register
    register(core)
    from game_controls import register as register_controls
    register_controls(core)
    menu=Menu()
    voice=HybridVoice(core);core.voice_controller=voice
    original_status=core.status
    def status():
        with core.lock:
            s=original_status()
            voice.refresh()
            s['voice']=voice.status()
            s['encoder_last']=getattr(core,'encoder_last',None)
            robot_busy=((s.get('robot') or {}).get('pending') or {}).get('phase') in ('home','moving','complete')
            if robot_busy:menu.close()
            s['menu_phase']=menu.phase
            s['voice']['can_start']=s['voice']['can_start'] and menu.phase=='closed'
            if menu.phase!='closed':s['voice']['start_reason']='Cierra el menu fisico'
            if voice.manual:
                # Quality diagnostics stay visible; a visual proposal cannot be
                # committed in explicit fallback mode.
                s['ready']=False;s['candidate']=None;s['promotion']=None
                if not robot_busy and not s.get('fault') and not s.get('sending') and not s.get('outcome') and not (s.get('robot') or {}).get('automatic_rival'):
                    s['ready_reason']='Respaldo de voz: comprueba la jugada y di CONFIRMAR'
            p=s.get('promotion')
            if robot_busy:s['hardware_menu']=None
            elif voice.active:
                s['ready']=s['ready'] and voice.physical_ready()
                s['ready_reason']=s['voice']['message']
                s['hardware_menu']=voice.view(update_phase=False) # same phase as the web state above
            elif p:
                opts=p['options'];i=opts.index(p['selected']) if p.get('selected') else 0
                ready=s.get('ready')
                s['hardware_menu']=dict(title='CORONACION',pos=p['base'],selected=NAMES[opts[i]].upper(),prev=NAMES[opts[(i-1)%4]],next=NAMES[opts[(i+1)%4]],detail='Coloca '+NAMES[opts[i]],hint='VERIFICACION AUTOMATICA' if s.get('expected') else 'PULSA PARA CONFIRMAR' if ready else ('GIRA PARA ELEGIR' if not p['fixed'] and not p.get('selected') else 'ESPERA LECTURA'),accent='G' if ready else 'Y')
            else:s['hardware_menu']=menu.view()
            s['switching']=core.switching
            s['game_actions']=options(s)
            return s
    core.status=status
    core.mqtt_start=lambda:start_mqtt(core,menu)
    register_voice(core,menu,voice)
    from voice_radio import run as radio_run
    original_lifespan=app.router.lifespan_context
    @asynccontextmanager
    async def lifespan(app):
        async with original_lifespan(app):
            task=asyncio.create_task(radio_run(core,voice))
            try:yield
            finally:
                task.cancel()
                try:await task
                except asyncio.CancelledError:pass
    app.router.lifespan_context=lifespan
    LOG.info('Menu fisico opcional activo. Gira a la cuarta pagina para abrirlo.')
    return app

class VoiceAction(BaseModel):
    action:str
    session:int
    revision:int
    value:str=''

def register_voice(core,menu,voice):
    @core.app.post('/api/voice/action',dependencies=[Depends(core.auth)])
    def voice_action(req:VoiceAction):
        with core.lock:
            voice.refresh()
            if req.session!=voice.session or req.revision!=core.revision:
                raise HTTPException(409,'La sesion ha cambiado; revisa la pantalla')
            try:
                if req.action=='mode':voice.set_mode(req.value)
                elif req.action=='start':
                    if menu.phase!='closed':raise ValueError('Cierra el menu fisico')
                    voice.start()
                elif req.action=='cancel':voice.cancel()
                elif req.action=='authorize':voice.authorize()
                elif req.action=='rewind':voice.rewind()
                elif req.action=='promotion':voice.choose(req.value)
                else:raise ValueError('Accion de voz no valida')
            except ValueError as exc:raise HTTPException(409,str(exc))
            return core.status()
