"""Battery-powered microphone diagnostic and word recognition over BLE; never moves pieces."""
import argparse,asyncio,secrets,sys
from pathlib import Path
from dotenv import dotenv_values
from bleak import BleakClient,BleakScanner
from voice_ble_protocol import NAME,SERVICE,COMMAND,RESULT,command,decode
from voice_command import VoiceCommand
from voice_console import validate,word_result
async def run(args):
    addr=args.address or dotenv_values(Path(__file__).resolve().parents[1]/'server'/'.env').get('VISION_VOICE_BLE_ADDRESS')
    print('Buscando',NAME,'...',flush=True)
    if addr:dev=await BleakScanner.find_device_by_address(addr,timeout=12)
    else:dev=await BleakScanner.find_device_by_filter(lambda d,a:a.local_name==NAME or d.name==NAME or SERVICE in [x.lower() for x in a.service_uuids],timeout=12)
    if not dev:raise RuntimeError('No se encuentra MCVoice. Comprueba carga, firmware y Bluetooth.')
    async with BleakClient(dev,timeout=15) as c:
        print('BLE conectado:',dev.address,flush=True)
        parser=VoiceCommand(min_confidence=0);pending={}
        def received(_,data):
            e=decode(data)
            if e and e['request'] in pending:
                f=pending[e['request']]
                if not f.done():f.set_result(e)
        await c.start_notify(RESULT,received)
        async def ask(op):
            rid=secrets.randbelow(0xffffffff)+1;f=asyncio.get_running_loop().create_future();pending[rid]=f
            try:
                await c.write_gatt_char(COMMAND,command(op,rid),response=True)
                return await asyncio.wait_for(f,10)
            finally:pending.pop(rid,None)
        st=await ask('s');print('PDM:', 'OK' if st['pdm'] else 'ERROR','| Modelo:', 'OK' if st['model'] else 'sin entrenar',flush=True)
        if not st['pdm']:return
        while c.is_connected:
            if (await asyncio.to_thread(input,'Enter para escuchar 1.5 s (q salir): ')).strip().lower()=='q':break
            print('Habla AHORA.',flush=True)
            out=await ask('r')
            if out['kind']==3:print('PDM error:',out['error'],'(1 inicio, 2 timeout, 3 ocupado)');parser.words.clear();continue
            print('Muestras:',out['samples'],'RMS:',out['rms'],'Pico:',out['peak'],flush=True)
            if out['kind']==2:
                status,move=(word_result(out['label']),None) if args.words else parser.feed(out['label'],out['confidence'])
                print(f"{out['label']} | confianza {out['confidence']:.3f} | {out['ms']} ms | {status} {move or ''}",flush=True)
                if move and not args.no_server:
                    try:print(await asyncio.to_thread(validate,move))
                    except Exception as exc:print('Validacion no disponible:',exc)
        await c.stop_notify(RESULT)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--address');p.add_argument('--no-server',action='store_true');p.add_argument('--words',action='store_true');a=p.parse_args()
    try:asyncio.run(run(a))
    except KeyboardInterrupt:pass
    except Exception as e:print('ERROR:',e);sys.exit(1)
