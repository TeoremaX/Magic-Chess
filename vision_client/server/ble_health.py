"""One read-only scan of the three roles. Close BLE clients before testing."""
import argparse,asyncio,os,sys
from pathlib import Path
from dotenv import dotenv_values
from ble_common import scan,candidates
from ble_protocol import ENCODER_NAME,ENCODER_SVC,DISPLAY_NAME,DISPLAY_SVC

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from edge_voice.voice_ble_protocol import NAME as VOICE_NAME,SERVICE as VOICE_SVC

ROLES=(
    ('Encoder y buzzer',ENCODER_NAME,ENCODER_SVC,'VISION_ENCODER_BLE_ADDRESS'),
    ('Pantalla',DISPLAY_NAME,DISPLAY_SVC,'VISION_DISPLAY_BLE_ADDRESS'),
    ('Microfono',VOICE_NAME,VOICE_SVC,'VISION_VOICE_BLE_ADDRESS'),
)

async def run(seconds,auto,details):
    cfg=dotenv_values(Path(__file__).with_name('.env'))
    print(f'Escaneando los tres dispositivos durante {seconds} s (sin conectar)...',flush=True)
    observations=await scan(seconds)
    all_ok=True
    for label,name,service,key in ROLES:
        pinned=None if auto else (os.getenv(key,cfg.get(key) or '') or '').strip() or None
        found=candidates(observations,name,service,pinned)
        if len(found)==1:
            d=found[0]
            print(f'[DETECTADO] {label}: {d.address} | {name} | '+('fijado' if pinned else 'automatico'))
        elif len(found)>1:
            print(f'[AMBIGUO] {label}: {", ".join(d.address for d in found)}. Fija solo el tuyo.')
            all_ok=False
        else:
            print(f'[NO VISIBLE] {label}: {name} | UUID {service}'+(f' | direccion fijada {pinned}' if pinned else ''))
            if pinned:
                others=candidates(observations,name,service)
                if others:print('  Se han visto otras direcciones del mismo tipo: '+', '.join(d.address for d in others))
            all_ok=False
    if details:
        print('\nTodos los anuncios:')
        for d,a in observations:print(d.address,a.local_name or d.name,a.service_uuids)
    print('\n'+('Tres roles visibles. Falta comprobar la conexion GATT.' if all_ok else
                 'No visible no significa averiado. Apaga otros clientes, alimenta por USB, pulsa RESET y repite.'))
    return 0 if all_ok else 2

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seconds',type=int,default=15,choices=range(5,61))
    p.add_argument('--auto-ble',action='store_true',help='Ignora direcciones guardadas en .env solo en esta prueba')
    p.add_argument('--details',action='store_true')
    a=p.parse_args()
    try:sys.exit(asyncio.run(run(a.seconds,a.auto_ble,a.details)))
    except KeyboardInterrupt:sys.exit(130)
