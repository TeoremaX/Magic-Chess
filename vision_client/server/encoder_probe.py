"""Isolated BLE encoder test: no MQTT, no move publication, no game server."""
import argparse,asyncio,os
from pathlib import Path
from ble_protocol import ENCODER_NAME,ENCODER_SVC,ENCODER_RX,ENCODER_TX,decode_event,EncoderSequence

async def run(a):
    from bleak import BleakClient
    from ble_common import find,send_sound
    device=await find(ENCODER_NAME,ENCODER_SVC,a.address)
    counts={'left':0,'right':0,'press':0,'invalid':0,'gaps':0};seq=EncoderSequence()
    async with BleakClient(device,timeout=15) as client:
        def receive(_,data):
            e=decode_event(data)
            if not e:
                counts['invalid']+=1;print('RX invalido:',data.hex(' '),flush=True);return
            accepted,gap=seq.accept(e)
            if not accepted:return
            counts['gaps']+=gap
            k='press' if e['event_type']=='confirm' else 'right' if e['delta']==1 else 'left'
            counts[k]+=1
            print(f"{k:>5} | delta={e['delta']:+d} | id={e['id']} | {data.hex(' ')} | {counts}",flush=True)
        await client.start_notify(ENCODER_TX,receive)
        print('Conectado',device.address,'| gira 10 pasos a cada lado y pulsa 3 veces. Ctrl+C para terminar.',flush=True)
        if a.edges:await client.write_gatt_char(ENCODER_RX,f'ENC|{a.edges}\n'.encode(),response=True)
        if a.reverse:await client.write_gatt_char(ENCODER_RX,b'ENC|reverse\n',response=True)
        if a.save:await client.write_gatt_char(ENCODER_RX,b'ENC|save\n',response=True)
        if a.sound:
            await send_sound(client,ENCODER_RX,a.sound)
            print(f'Comando de sonido {a.sound} entregado por BLE; comprueba si se oye (BLE no garantiza salida acustica).',flush=True)
        try:
            deadline=asyncio.get_running_loop().time()+a.seconds if a.seconds else float('inf')
            while client.is_connected and asyncio.get_running_loop().time()<deadline:await asyncio.sleep(.2)
        finally:print('Totales:',counts,flush=True)
if __name__=='__main__':
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name('.env'))
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--address',default=os.getenv('VISION_ENCODER_BLE_ADDRESS') or None)
    p.add_argument('--sound',choices=('demo','sweep','ok','reject','rival','check','mate','finish'),help='Prueba aislada del buzzer, sin servidor ni MQTT');p.add_argument('--seconds',type=int,choices=range(5,121),help='Termina automaticamente tras estos segundos');
    p.add_argument('--edges',type=int,choices=(2,4));p.add_argument('--reverse',action='store_true');p.add_argument('--save',action='store_true')
    try:asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:pass
