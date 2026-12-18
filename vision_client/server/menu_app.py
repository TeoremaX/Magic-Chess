"""Opt-in app factory, compatible with the original on-disk server.
Start instead of stockfish_auto:create_app; does not modify app.py."""
import json,logging,os,threading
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
        s=core.status()
        if core.switching or getattr(core,"action_busy",False):return
        promo=s.get('promotion')
        if promo:
            if menu.phase!='closed':menu.close()
            if promo['fixed']:
                if typ=='confirm':core.confirm_with_feedback('encoder')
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
    original_status=core.status
    def status():
        with core.lock:
            s=original_status()
            p=s.get('promotion')
            if p:
                opts=p['options'];i=opts.index(p['selected']) if p.get('selected') else 0
                ready=s.get('ready')
                s['hardware_menu']=dict(title='CORONACION',pos=p['base'],selected=NAMES[opts[i]].upper(),prev=NAMES[opts[(i-1)%4]],next=NAMES[opts[(i+1)%4]],detail='Coloca '+NAMES[opts[i]],hint='PULSA PARA CONFIRMAR' if ready else ('GIRA PARA ELEGIR' if not p['fixed'] and not p.get('selected') else 'ESPERA LECTURA'),accent='G' if ready else 'Y')
            else:s['hardware_menu']=menu.view()
            s['switching']=core.switching
            s['game_actions']=options(s)
            return s
    core.status=status
    core.mqtt_start=lambda:start_mqtt(core,menu)
    LOG.info('Menu fisico opcional activo. Gira a la cuarta pagina para abrirlo.')
    return app
