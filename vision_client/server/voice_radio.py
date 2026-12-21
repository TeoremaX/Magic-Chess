"""BLE central. Guided firmware acknowledges actual PDM start before the speech cue."""
import asyncio,logging,os,secrets,random,time
from edge_voice.voice_ble_protocol import NAME,SERVICE,COMMAND,RESULT,command,decode,capture_duration
LOG=logging.getLogger('uvicorn.error.vision.voice')

def process_result(core,controller,ticket,event):
    """Call under the core lock; the final BLE result and commit are atomic."""
    if controller.result(ticket,event):
        try:return core.confirm_with_feedback('voice-manual')
        except (ValueError,OSError) as exc:LOG.warning('Voz de respaldo rechazada: %s',str(exc)[:120])
    return None

async def run(core,controller):
    async def locked(fn,*args):
        def call():
            with core.lock:return fn(*args)
        return await asyncio.to_thread(call)
    try:
        from bleak import BleakClient
        from ble_common import find
    except ImportError:
        await locked(controller.set_link,False,'Instala bleak para usar la voz');return
    address=os.getenv('VISION_VOICE_BLE_ADDRESS') or None
    while True:
        try:
            if await locked(lambda:controller.mode)=='vision':
                await locked(controller.set_link,False,'Voz desactivada')
                await asyncio.sleep(1);continue
            await locked(controller.set_link,False,'Buscando MCVoice')
            device=await find(NAME,SERVICE,address)
            async with BleakClient(device,timeout=15) as client:
                loop=asyncio.get_running_loop();pending={};guided=False;guided_seconds=3.0
                def deliver(event):
                    pair=pending.get(event['request'])
                    if pair is None:return
                    future,start=pair
                    target=start if event['kind']==4 else future
                    if not target.done():target.set_result(event)
                def receive(_,data):
                    e=decode(data)
                    if e is not None:
                        e['received_at']=time.monotonic()
                        loop.call_soon_threadsafe(deliver,e)
                await client.start_notify(RESULT,receive)
                async def ask(op,ticket=None):
                    rid=secrets.randbelow(0xffffffff)+1
                    future=loop.create_future();start=loop.create_future();pending[rid]=(future,start)
                    try:
                        await asyncio.wait_for(client.write_gatt_char(COMMAND,command(op,rid),response=True),5)
                        if op=='g':
                            done,_=await asyncio.wait((start,future),timeout=3,return_when=asyncio.FIRST_COMPLETED)
                            if start not in done:
                                if future in done:return future.result()
                                raise RuntimeError('No llego ACK de inicio PDM')
                            if ticket is not None:
                                ack=start.result()
                                await locked(controller.capture_started,ticket,capture_duration(ack,guided_seconds),ack['received_at'])
                        elif ticket is not None:
                            # Legacy firmware: approximate start from GATT write; no artificial 800 ms delay.
                            await locked(controller.capture_started,ticket,1.5)
                        return await asyncio.wait_for(future,10)
                    finally:
                        pending.pop(rid,None);start.cancel()
                        if not future.done():future.cancel()
                async def health():
                    nonlocal guided,guided_seconds
                    st=await ask('s')
                    if st['kind']!=0 or not st['pdm'] or not st['model']:
                        raise RuntimeError('MCVoice sin microfono o modelo listo')
                    guided=st['guided'];guided_seconds=capture_duration(st)
                    await locked(controller.set_link,True,'MCVoice conectado; '+(f'captura guiada {guided_seconds:g} s' if guided else 'firmware anterior 1.5 s'),guided,guided_seconds)
                await health()
                LOG.info('MCVoice BLE conectado: %s (%s)',device.address,f'guiado {guided_seconds:g} s' if guided else 'legado 1.5 s')
                last_health=loop.time()
                while client.is_connected and await locked(lambda:controller.mode)!='vision':
                    ticket=await locked(controller.claim)
                    if ticket:
                        if not await locked(controller.ticket_live,ticket):continue
                        if not await locked(controller.capture_allowed):
                            await locked(controller.result,ticket,{})
                            continue
                        result=await ask('g' if guided else 'r',ticket)
                        await locked(process_result,core,controller,ticket,result)
                        last_health=loop.time()
                    elif loop.time()-last_health>=8:
                        await health();last_health=loop.time()
                    else:await asyncio.sleep(.08)
                await client.stop_notify(RESULT)
        except asyncio.CancelledError:raise
        except Exception as exc:
            LOG.info('MCVoice BLE: %s; reintentando',str(exc)[:120])
        finally:
            await locked(controller.set_link,False,'MCVoice desconectado')
        await asyncio.sleep(2+random.random()*2)
