"""BLE encoder -> existing local MQTT, official state -> buzzer. One bridge/board."""
import argparse,asyncio,os,json,threading,urllib.request,time,random
from pathlib import Path
from dotenv import load_dotenv
from bleak import BleakClient
import paho.mqtt.client as mqtt
from ble_protocol import *
from ble_common import find,send_sound
from hardware_state import Feedback,led_state

def read_state(url,token):
    req=urllib.request.Request(url+'/api/state',headers={'X-Magic-Token':token})
    with urllib.request.urlopen(req,timeout=1.5) as r:return json.load(r)

async def run(a):
    token=os.environ.get('VISION_TOKEN','');board=os.environ.get('VISION_BOARD_ID','board_01')
    if not token:raise SystemExit('Configura .env')
    online=threading.Event()
    m=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=f'ble-encoder-{board}')
    if os.getenv('VISION_MQTT_USER'):m.username_pw_set(os.getenv('VISION_MQTT_USER'),os.getenv('VISION_MQTT_PASSWORD',''))
    def connected(c,u,f,rc,p):
        if not rc.is_failure:online.set();print('MQTT conectado',flush=True)
    def disconnected(c,u,f,rc,p):online.clear()
    m.on_connect=connected;m.on_disconnect=disconnected
    m.connect_async(os.getenv('VISION_MQTT_HOST','127.0.0.1'),int(os.getenv('VISION_MQTT_PORT','1883')),30)
    m.loop_start()
    try:
        while True:
            try:
                dev=await find(ENCODER_NAME,ENCODER_SVC,a.address)
                async with BleakClient(dev,timeout=15) as client:
                    feedback=Feedback();last_led=None;led_at=0;sequence=EncoderSequence()
                    def received(_,data):
                        e=decode_event(data)
                        if not e:return
                        accepted,gap=sequence.accept(e)
                        if not accepted:return
                        if gap:
                            print(f'BLE: faltan {gap} eventos; comprueba el menu antes de confirmar',flush=True)
                            if e['event_type']=='confirm':
                                print('Confirmacion descartada tras salto; verifica pantalla y vuelve a pulsar',flush=True);return
                        if not online.is_set():print('Sin MQTT; vuelve a pulsar cuando conecte',flush=True);return
                        e['board_id']=board;e['bridge_event_time']=time.time()
                        info=m.publish(f'magic/{board}/vision/button',json.dumps(e),qos=1,retain=False)
                        print(e if not info.rc else 'Error MQTT: vuelve a pulsar',flush=True)
                    await client.start_notify(ENCODER_TX,received)
                    print('Encoder BLE conectado:',dev.address,flush=True)
                    while client.is_connected:
                        try:s=await asyncio.to_thread(read_state,a.url,token)
                        except Exception:feedback.clear();await asyncio.sleep(.5);continue
                        tone=feedback.update(s)
                        if tone and not a.mute:await send_sound(client,ENCODER_RX,tone);print('Sonido:',tone,flush=True)
                        light=led_state(s)
                        if light!=last_led or time.monotonic()-led_at>3:
                            await client.write_gatt_char(ENCODER_RX,('LED|'+light+'\n').encode('ascii'),response=True)
                            last_led=light;led_at=time.monotonic()
                        await asyncio.sleep(.17)
            except Exception as exc:print('Encoder BLE: reconectando:',exc,flush=True)
            await asyncio.sleep(2+random.random()*2)
    finally:m.disconnect();m.loop_stop()

if __name__=='__main__':
    load_dotenv(Path(__file__).with_name('.env'))
    p=argparse.ArgumentParser();p.add_argument('--address',default=os.getenv('VISION_ENCODER_BLE_ADDRESS') or None);p.add_argument('--url',default='http://127.0.0.1:8001');p.add_argument('--mute',action='store_true')
    try:asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:pass
