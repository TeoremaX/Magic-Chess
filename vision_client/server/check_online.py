"""Non-destructive checks. Never publishes a move, resets a game or prints passwords."""
import argparse,os,socket,ssl,threading,uuid
from pathlib import Path
from dotenv import load_dotenv
HERE=Path(__file__).resolve().parent
load_dotenv(HERE/'.env')

def azure(game,peer):
    import paho.mqtt.client as mqtt
    import re
    for val in (game,peer):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',val):raise ValueError('ID invalido')
    host=os.environ['VISION_REMOTE_HOST'];port=int(os.getenv('VISION_REMOTE_PORT','8883'))
    if os.getenv('VISION_REMOTE_TLS','1')!='1':raise ValueError('La prueba exige TLS')
    ca=os.getenv('VISION_REMOTE_CA')
    if not ca:raise ValueError('Falta VISION_REMOTE_CA')
    ca=Path(ca)
    if not ca.is_absolute():ca=HERE/ca
    if not ca.is_file():raise ValueError('No se encuentra el certificado CA: '+str(ca))
    user=os.environ['VISION_REMOTE_USER'];pw=os.environ['VISION_REMOTE_PASSWORD']
    if not user or not pw:raise ValueError('Configura la contrasena real en .env; no la compartas')
    if pw=='PASS_BOARD_01':print('Aviso: confirma con tu companero si es una contrasena real o un ejemplo.')
    ctx=ssl.create_default_context(cafile=str(ca))
    with socket.create_connection((host,port),timeout=10) as raw:
        with ctx.wrap_socket(raw,server_hostname=host) as sock:
            print('TLS OK:',sock.version(),'| certificado verificado')
    topic=f'magic/v2/board/{user}/match_start'
    done=threading.Event();result={}
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='magic-probe-'+uuid.uuid4().hex[:12])
    c.username_pw_set(user,pw);c.tls_set_context(ctx)
    def conn(client,userdata,flags,reason,properties):
        print('MQTT:',str(reason),flush=True)
        if reason.is_failure:result['error']='MQTT rechazo autenticacion';done.set();return
        code,_=client.subscribe([(topic,1),('magic/v2/games/+/moves/#',1),('magic/v2/games/+/events',1)])
        if code!=mqtt.MQTT_ERR_SUCCESS:result['error']='No se pudo solicitar la suscripcion';done.set()
    def sub(client,userdata,mid,reasons,properties):
        result['ok']=bool(reasons) and all(not r.is_failure for r in reasons);done.set()
    c.on_connect=conn;c.on_subscribe=sub
    c.connect(host,port,30);c.loop_start()
    try:
        if not done.wait(12):raise TimeoutError('Sin CONNACK/SUBACK')
        if not result.get('ok'):raise RuntimeError(result.get('error','ACL de suscripcion rechazada'))
        print('SUBACK OK:',topic)
        print('No se ha publicado ninguna jugada. La ACL de escritura se comprueba durante la partida acordada.')
    finally:c.disconnect();c.loop_stop()

def lichess():
    import requests
    token=os.environ.get('VISION_LICHESS_TOKEN','');user=os.environ.get('VISION_LICHESS_USER','')
    if not token or not user:raise ValueError('Configura VISION_LICHESS_USER y VISION_LICHESS_TOKEN')
    r=requests.get('https://lichess.org/api/account',headers={'Authorization':'Bearer '+token},timeout=12)
    if r.status_code!=200:raise RuntimeError(f'Lichess HTTP {r.status_code}')
    account=r.json()
    if account.get('id','').lower()!=user.lower():raise ValueError('El token corresponde a otro usuario')
    print('Cuenta Lichess verificada:',account.get('username',user))
    print('Comprueba en Lichess que el token tenga permiso board:play; esta prueba no crea partidas.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('service',choices=['azure','lichess']);p.add_argument('--game',default='prueba-001');p.add_argument('--peer',default='board_02');a=p.parse_args()
    try:
        azure(a.game,a.peer) if a.service=='azure' else lichess()
    except Exception as e:
        print('ERROR:',str(e));raise SystemExit(1)
