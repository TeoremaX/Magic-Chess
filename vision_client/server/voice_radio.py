"""BLE central for the existing MCVoice firmware. No audio leaves the nRF52840."""
import asyncio,logging,os,secrets
from edge_voice.voice_ble_protocol import NAME,SERVICE,COMMAND,RESULT,command,decode
LOG=logging.getLogger('vision.voice')


async def run(core,controller):
    async def locked(fn,*args):
        def call():
            with core.lock:return fn(*args)
        return await asyncio.to_thread(call)
    try:
        from bleak import BleakClient
        from ble_common import find
    except ImportError:
        await locked(controller.set_link,False,'Instala bleak para usar la voz')
        return
    address=os.getenv('VISION_VOICE_BLE_ADDRESS') or None
    while True:
        try:
            if await locked(lambda:controller.mode)=='vision':
                await locked(controller.set_link,False,'Voz desactivada')
                await asyncio.sleep(1);continue
            await locked(controller.set_link,False,'Buscando MCVoice')
            device=await find(NAME,SERVICE,address)
            async with BleakClient(device,timeout=15) as client:
                loop=asyncio.get_running_loop()
                pending={}
                def deliver(event):
                    future=pending.get(event['request'])
                    if future is not None and not future.done():future.set_result(event)
                def receive(_,data):
                    e=decode(data)
                    if e is not None:loop.call_soon_threadsafe(deliver,e)
                await client.start_notify(RESULT,receive)
                async def ask(op):
                    rid=secrets.randbelow(0xffffffff)+1
                    future=loop.create_future();pending[rid]=future
                    try:
                        await asyncio.wait_for(client.write_gatt_char(COMMAND,command(op,rid),response=True),5)
                        return await asyncio.wait_for(future,10)
                    finally:
                        pending.pop(rid,None)
                async def health():
                    st=await ask('s')
                    if st['kind']!=0 or not st['pdm'] or not st['model']:
                        raise RuntimeError('MCVoice sin microfono o modelo listo')
                    await locked(controller.set_link,True,'MCVoice conectado; modelo OK')
                await health()
                LOG.info('MCVoice BLE conectado: %s',device.address)
                last_health=loop.time()
                while client.is_connected and await locked(lambda:controller.mode)!='vision':
                    ticket=await locked(controller.claim)
                    if ticket:
                        # Give the physical screen/web time to show HABLA AHORA.
                        await asyncio.sleep(.8)
                        if not await locked(controller.ticket_live,ticket):continue
                        if not await locked(controller.synchronized):
                            await locked(controller.result,ticket,{})
                            continue
                        result=await ask('r')
                        await locked(controller.result,ticket,result)
                        last_health=loop.time()
                    elif loop.time()-last_health>=8:
                        await health();last_health=loop.time()
                    else:await asyncio.sleep(.1)
                await client.stop_notify(RESULT)
        except asyncio.CancelledError:raise
        except Exception as exc:
            LOG.info('MCVoice BLE: %s; reintentando',str(exc)[:120])
        finally:
            await locked(controller.set_link,False,'MCVoice desconectado')
        await asyncio.sleep(2)
