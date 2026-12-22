"""One local console for the existing Magic Chess processes; no reinstall or flash."""
import argparse,os,signal,shutil,socket,subprocess,sys,threading,time
from pathlib import Path
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parent
SERVER=ROOT/'server'
WEB=ROOT/'web'
ADDRESS_KEYS=('VISION_ENCODER_BLE_ADDRESS','VISION_DISPLAY_BLE_ADDRESS','VISION_VOICE_BLE_ADDRESS')
LOCAL_KLIPPER_PROFILE=ROOT.parent/'calibracion_pinza.env'


def child_environment(auto_ble,base=None,*,klipper=False,voice_local=False):
    env=dict(os.environ if base is None else base)
    env.update(PYTHONUNBUFFERED='1',PYTHONIOENCODING='utf-8')
    if auto_ble:
        # dotenv's default override=False preserves these empty values.
        # This is scoped to the children, not a rewrite of the user's .env.
        for key in ADDRESS_KEYS:env[key]=''
    if klipper:
        # Explicit opt-in; a profile on disk never enables motor control by itself.
        env['VISION_PRINTER_MODE']='klipper'
        env['VISION_KLIPPER_ENV']=str(LOCAL_KLIPPER_PROFILE)
    if voice_local:
        env['VISION_PRINTER_VOICE_LOCAL']='1'
    return env


def listening(host,port):
    try:
        with socket.create_connection((host,port),timeout=.5):return True
    except OSError:return False


def relay(label,stream):
    for line in stream:
        print(f'[{label}] {line.rstrip()}',flush=True)


def launch(children,label,args,cwd,env):
    flags={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
    p=subprocess.Popen(args,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       text=True,encoding='utf-8',errors='replace',bufsize=1,**flags)
    children.append((label,p))
    threading.Thread(target=relay,args=(label,p.stdout),daemon=True).start()
    return p


def wait_port(host,port,child,seconds=40):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if child.poll() is not None:raise RuntimeError(f'Proceso terminado al iniciar puerto {port}. Revisa la salida anterior.')
        if listening(host,port):return
        time.sleep(.25)
    raise RuntimeError(f'El puerto {port} no se abrio; revisa mensajes anteriores.')


def terminate_children(children):
    # Only processes started by this run; never stop a preexisting Windows service.
    for label,p in reversed(children):
        if p.poll() is not None:continue
        print(f'Cerrando {label}...',flush=True)
        try:
            if os.name=='nt':
                # Kill the owned process tree (npm.cmd launches node).
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,timeout=8,check=False)
            else:os.killpg(p.pid,signal.SIGTERM)
            p.wait(timeout=3)
        except (OSError,subprocess.TimeoutExpired):
            if p.poll() is None:p.kill()


def main(auto_ble,klipper=False,voice_local=False):
    config=dotenv_values(SERVER/'.env',encoding='utf-8-sig')
    env=child_environment(auto_ble,klipper=klipper,voice_local=voice_local)
    def cfg(k,default=''):return env.get(k,config.get(k,default)) or default
    if len(cfg('VISION_TOKEN'))<16 or cfg('VISION_TOKEN')=='replace-with-long-random-token':
        raise RuntimeError('Configura el VISION_TOKEN existente en server/.env antes de iniciar.')
    if cfg('VISION_MQTT_ENABLED','0')!='1':
        raise RuntimeError('Activa VISION_MQTT_ENABLED=1 en server/.env para usar encoder y buzzer.')
    if cfg('VISION_PRINTER_MODE','off')=='klipper':
        raw=cfg('VISION_KLIPPER_ENV') or str(LOCAL_KLIPPER_PROFILE)
        path=Path(raw).expanduser()
        if not path.is_absolute():path=SERVER/path
        path=path.resolve()
        if not path.is_file():
            raise RuntimeError(f'No existe el perfil de impresora: {path}. No se ha modificado ningun .env.')
        env['VISION_KLIPPER_ENV']=str(path)
        # Validate before the BLE scan; loading calibration must not connect to motors.
        sys.path.insert(0,str(SERVER))
        try:
            from robot_bridge import klipper_settings
            klipper_settings(str(path))
        finally:
            sys.path.pop(0)
        print(f'[IMPRESORA] Klipper: {path}. Se requiere armar desde la interfaz.',flush=True)
    if not (WEB/'node_modules').is_dir():raise RuntimeError('Faltan dependencias web; ejecuta setup.ps1 primero.')
    npm=shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    if not npm:raise RuntimeError('No se encuentra npm; instala Node.js o revisa PATH.')
    for port in (8001,5173):
        if listening('127.0.0.1',port):
            raise RuntimeError(f'Puerto {port} ocupado. Cierra la sesion anterior; no se ha detenido ningun proceso.')
    # Scan before the central clients occupy the radios. Missing devices do
    # not block startup; the bridges reconnect when the user powers them on.
    probe=[sys.executable,'-u','ble_health.py','--seconds','12']
    if auto_ble:probe.append('--auto-ble')
    result=subprocess.run(probe,cwd=SERVER,env=env,check=False)
    if result.returncode:
        print('[BLE] Diagnostico no completo. Los puentes reintentaran automaticamente.',flush=True)
    children=[]
    try:
        host=cfg('VISION_MQTT_HOST','127.0.0.1');port=int(cfg('VISION_MQTT_PORT','1883'))
        if listening(host,port):
            print(f'[MQTT] Se reutiliza el broker existente {host}:{port}.',flush=True)
        else:
            if host not in ('127.0.0.1','localhost') or port!=1883:
                raise RuntimeError('Broker configurado no disponible. El lanzador solo inicia el broker local en 127.0.0.1:1883.')
            exe=shutil.which('mosquitto')
            if not exe and os.name=='nt':
                guess=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'mosquitto'/'mosquitto.exe'
                if guess.is_file():exe=str(guess)
            if not exe:raise RuntimeError('No se encuentra Mosquitto.')
            broker=launch(children,'MQTT',[exe,'-c',str(ROOT/'deploy'/'mosquitto-local.conf'),'-v'],ROOT,env)
            wait_port(host,port,broker,15)
        print('[BLE] '+('deteccion automatica por rol/UUID (sin editar .env).' if auto_ble else 'se respetan las direcciones opcionales de .env.'),flush=True)
        server=launch(children,'SERVIDOR',[sys.executable,'-u','-m','uvicorn','menu_app:create_app','--factory',
                       '--host','127.0.0.1','--port','8001','--no-access-log'],SERVER,env)
        wait_port('127.0.0.1',8001,server)
        launch(children,'ENCODER',[sys.executable,'-u','encoder_ble_bridge.py'],SERVER,env)
        time.sleep(2)
        launch(children,'PANTALLA',[sys.executable,'-u','display_menu_ble_bridge.py'],SERVER,env)
        command=['cmd.exe','/d','/c','npm.cmd','run','dev'] if os.name=='nt' else [npm,'run','dev']
        web=launch(children,'WEB',command,WEB,env)
        wait_port('127.0.0.1',5173,web)
        print('\nAbre http://localhost:5173 y conecta con tu token habitual. El microfono se conecta desde SERVIDOR.',flush=True)
        print('Deja esta terminal abierta. Ctrl+C para cerrar los procesos de esta sesion (no durante un envio pendiente).',flush=True)
        while True:
            for label,p in children:
                if p.poll() is not None:raise RuntimeError(f'{label} termino (codigo {p.returncode}). Revisa la salida; se cierran los procesos de esta sesion.')
            time.sleep(.5)
    finally:
        terminate_children(children)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--auto-ble',action='store_true',help='Detecta un dispositivo por rol sin usar direcciones BLE guardadas; no modifica .env')
    p.add_argument('--klipper',action='store_true',help='Usa calibracion_pinza.env de la raiz; no modifica .env ni arma la impresora')
    p.add_argument('--voice-local',action='store_true',help='Permite ejecutar una jugada propia dictada tras autorizacion')
    a=p.parse_args()
    try:main(a.auto_ble,a.klipper,a.voice_local)
    except KeyboardInterrupt:print('\nSesion cerrada.',flush=True)
    except (OSError,RuntimeError,ValueError) as e:print('ERROR:',str(e),file=sys.stderr);sys.exit(1)
