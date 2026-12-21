"""Isolated BLE word test; optional labeled rounds and local CSV. Never moves pieces."""
import argparse,asyncio,csv,random,secrets,sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from dotenv import dotenv_values
from bleak import BleakClient
from voice_ble_protocol import NAME,SERVICE,COMMAND,RESULT,command,decode,capture_duration
from dataset_store import LABELS
from voice_command import VoiceCommand
from voice_console import validate,word_result
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from ble_common import find

def save_report(rows):
    if not rows:return
    out=Path(__file__).resolve().parent/'results'/('live_ble_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.csv')
    out.parent.mkdir(exist_ok=True)
    with out.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print('Resumen por palabra:')
    for label in LABELS:
        group=[r for r in rows if r['expected']==label]
        if group:
            good=sum(r['correct'] for r in group)
            errors=Counter(r['predicted'] for r in group if not r['correct'])
            print(f'{label:12} {good}/{len(group)} | fallos: {dict(errors)}')
    print('CSV:',out)

async def run(args):
    addr=args.address or (None if args.auto_ble else dotenv_values(Path(__file__).resolve().parents[1]/'server'/'.env').get('VISION_VOICE_BLE_ADDRESS'))
    print('Buscando',NAME,'...',flush=True)
    dev=await find(NAME,SERVICE,addr)
    log=[];schedule=[]
    if args.rounds:
        for i in range(args.rounds):
            batch=list(LABELS);random.Random(args.seed+i).shuffle(batch);schedule.extend(batch)
    try:
        async with BleakClient(dev,timeout=15) as c:
            print('BLE conectado:',dev.address,flush=True)
            parser=VoiceCommand(min_confidence=0);pending={};loop=asyncio.get_running_loop()
            def deliver(e):
                pair=pending.get(e['request'])
                if pair:
                    target=pair[e['kind']==4]
                    if not target.done():target.set_result(e)
            def received(_,data):
                e=decode(data)
                if e:loop.call_soon_threadsafe(deliver,e)
            await c.start_notify(RESULT,received)
            async def ask(op):
                rid=secrets.randbelow(0xffffffff)+1;f=loop.create_future();start=loop.create_future();pending[rid]=(f,start)
                try:
                    await asyncio.wait_for(c.write_gatt_char(COMMAND,command(op,rid),response=True),5)
                    if op=='g':
                        done,_=await asyncio.wait((start,f),timeout=3,return_when=asyncio.FIRST_COMPLETED)
                        if start not in done:
                            if f in done:return f.result()
                            raise RuntimeError('No llego ACK PDM')
                        print(f'HABLA AHORA ({capture_duration(start.result(),guided_seconds):g} s; una sola palabra).',flush=True)
                    elif op=='r':print('HABLA AHORA (1.5 s, firmware legado).',flush=True)
                    return await asyncio.wait_for(f,10)
                finally:pending.pop(rid,None);start.cancel()
            st=await ask('s');guided=st['guided'] and not args.legacy;guided_seconds=capture_duration(st)
            print('PDM:', 'OK' if st['pdm'] else 'ERROR','| Modelo:', 'OK' if st['model'] else 'sin entrenar','| Captura:', f'guiada {guided_seconds:g} s' if guided else 'legado 1.5 s',flush=True)
            if not st['pdm']:return
            if args.require_guided and not guided:
                raise RuntimeError('El Sense no anuncia captura guiada: carga voice_tinyml.ino actualizado y verifica que estas conectado al dispositivo correcto.')
            if args.require_guided and not st['model']:
                raise RuntimeError('El Sense no tiene modelo; conserva voice_model.h y recompila.')
            total=len(schedule);step=0
            while c.is_connected:
                expected=''
                if args.rounds:
                    if step>=total:break
                    expected=schedule[step];step+=1
                    instruction='ruido ambiente' if expected=='ruido' else 'una palabra ajena al vocabulario' if expected=='desconocido' else expected
                    if (await asyncio.to_thread(input,f'[{step}/{total}] {instruction} — Enter para preparar, q salir: ')).strip().lower()=='q':break
                else:
                    line=(await asyncio.to_thread(input,'Clase esperada (Enter libre, q salir): ' if args.words else 'Enter para escuchar (q salir): ')).strip().lower()
                    if line=='q':break
                    if args.words and line and line not in LABELS:print('Clase no valida:',', '.join(LABELS));continue
                    expected=line if args.words else ''
                print('Preparate...',flush=True);await asyncio.sleep(1)
                out=await ask('g' if guided else 'r')
                if out['kind']==3:print('PDM error:',out['error']);parser.words.clear();continue
                print('Muestras del modelo:',out['samples'],'RMS:',out['rms'],'Pico:',out['peak'],flush=True)
                if out['kind']==2:
                    label=out['label']
                    if args.words or args.rounds:
                        print(label,word_result(label,expected),f"confianza {out['confidence']:.3f}",flush=True)
                        if expected:log.append(dict(expected=expected,predicted=label,confidence=out['confidence'],rms=out['rms'],peak=out['peak'],ms=out['ms'],mode='guided' if guided else 'legacy',correct=int(label==expected),condition=args.condition,model_id=args.model_id,participant=args.participant))
                    else:
                        status,move=parser.feed(label,out['confidence']);print(label,out['confidence'],status,move or '',flush=True)
                        if move and not args.no_server:
                            try:print(await asyncio.to_thread(validate,move))
                            except Exception as exc:print('Validacion no disponible:',exc)
            await c.stop_notify(RESULT)
    finally:save_report(log)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--address');p.add_argument('--auto-ble',action='store_true',help='Ignora direccion guardada; detecta un unico MCVoice');p.add_argument('--no-server',action='store_true');p.add_argument('--words',action='store_true')
    p.add_argument('--rounds',type=int,choices=range(1,11),help='Rondas etiquetadas de las 20 clases');p.add_argument('--seed',type=int,default=42);p.add_argument('--legacy',action='store_true')
    p.add_argument('--require-guided',action='store_true',help='No permite volver silenciosamente a captura de 1.5 s')
    p.add_argument('--condition',default='no_documentada',choices=('no_documentada','silencio','ruido','conversacion'))
    p.add_argument('--model-id',default='no_documentado');p.add_argument('--participant',default='no_documentado',help='Identificador anonimo, no nombre')
    a=p.parse_args()
    if a.require_guided and a.legacy:p.error('--require-guided y --legacy son incompatibles')
    try:asyncio.run(run(a))
    except KeyboardInterrupt:pass
    except Exception as e:print('ERROR:',e);sys.exit(1)
