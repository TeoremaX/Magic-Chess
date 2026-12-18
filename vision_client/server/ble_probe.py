"""Standalone connection test. Does not publish to MQTT or modify a match."""
import argparse,asyncio
from bleak import BleakScanner,BleakClient
from ble_protocol import *
from ble_common import find,send_display,send_sound

async def run(a):
    if a.role=='scan':
        for dev,adv in (await BleakScanner.discover(timeout=8,return_adv=True)).values():
            print(dev.address,adv.local_name or dev.name,adv.service_uuids)
        return
    display=a.role=='display'
    dev=await find(DISPLAY_NAME if display else ENCODER_NAME,DISPLAY_SVC if display else ENCODER_SVC,a.address)
    print('Encontrado:',dev.address,flush=True)
    async with BleakClient(dev,timeout=15) as client:
        print('BLE conectado:',dev.address,flush=True)
        if display:
            for _ in range(5):
                await send_display(client,DISPLAY_RX,'MC2|CONFIRMA|BLANCAS|N|g1f3|PROPUESTA|2|0|LOCAL|OK|OK|--|0')
                await asyncio.sleep(1)
        else:
            sequence=EncoderSequence();stats={'left':0,'right':0,'confirm':0,'missing':0,'duplicate':0}
            def received(_,data):
                e=decode_event(data)
                if not e:return
                ok,gap=sequence.accept(e)
                if not ok:stats['duplicate']+=1;return
                stats['missing']+=gap
                stats['confirm' if e['event_type']=='confirm' else 'right' if e['delta']==1 else 'left']+=1
                print('Evento:',e,'| perdidos:',gap,flush=True)
            await client.start_notify(ENCODER_TX,received)
            await send_sound(client,ENCODER_RX,'demo')
            print('Gira y pulsa durante 30 segundos.',flush=True)
            await asyncio.sleep(30)
            print("Resumen:",stats,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('role',choices=['scan','display','encoder']);p.add_argument('--address')
    try:asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:pass
