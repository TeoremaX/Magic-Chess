"""Same display state projection as display_pro_bridge, using BLE instead of COM."""
import argparse,asyncio,os,json,time,urllib.request,random
from pathlib import Path
from dotenv import load_dotenv
from bleak import BleakClient
from ble_protocol import DISPLAY_NAME, DISPLAY_SVC, DISPLAY_RX
from ble_common import find,send_display
from hardware_state import Feedback,frame
from hardware_menu import menu_frame

def read_state(url,token):
    req=urllib.request.Request(url+'/api/state',headers={'X-Magic-Token':token})
    with urllib.request.urlopen(req,timeout=2) as r:return json.load(r)

async def run(a):
    token=os.environ.get('VISION_TOKEN','')
    if not token:raise SystemExit('Configura .env')
    while True:
        try:
            dev=await find(DISPLAY_NAME,DISPLAY_SVC,a.address)
            async with BleakClient(dev,timeout=15) as client:
                print('Pantalla BLE conectada:',dev.address,flush=True)
                feedback=Feedback();last=None;last_sent=0
                while client.is_connected:
                    try:
                        s=await asyncio.to_thread(read_state,a.url,token)
                    except Exception as exc:
                        print('Servidor no disponible:',type(exc).__name__,flush=True)
                        feedback.clear();await asyncio.sleep(1);continue
                    feedback.update(s)
                    msg=menu_frame(s.get("hardware_menu")) or frame(s,time.monotonic()<feedback.rejected_until)
                    if msg!=last or time.monotonic()-last_sent>=2.0:
                        await send_display(client,DISPLAY_RX,msg)
                        last_sent=time.monotonic()
                        if msg!=last:print(msg.strip(),flush=True);last=msg
                    await asyncio.sleep(.08)
        except Exception as exc:print('Pantalla BLE: reconectando:',exc,flush=True)
        await asyncio.sleep(2+random.random()*2)

if __name__=='__main__':
    load_dotenv(Path(__file__).with_name('.env'))
    p=argparse.ArgumentParser();p.add_argument('--address',default=os.getenv('VISION_DISPLAY_BLE_ADDRESS') or None);p.add_argument('--url',default='http://127.0.0.1:8001')
    try:asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:pass
