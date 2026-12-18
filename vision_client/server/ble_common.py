import asyncio
from bleak import BleakScanner, BleakClient
from ble_protocol import display_chunks

async def find(name, service, address=None):
    if address:
        device=await BleakScanner.find_device_by_address(address,timeout=10)
    else:
        def match(device,adv):
            return (adv.local_name==name or device.name==name or service.lower() in [s.lower() for s in adv.service_uuids])
        device=await BleakScanner.find_device_by_filter(match,timeout=10)
    if device is None:raise RuntimeError('No se encuentra '+name)
    return device

async def send_display(client, characteristic, frame):
    for chunk in display_chunks(frame):
        await asyncio.wait_for(client.write_gatt_char(characteristic,chunk,response=True),timeout=5)
        await asyncio.sleep(.035) # give ArduinoBLE polling time between small writes

async def send_sound(client,characteristic, sound):
    data=('SOUND|'+sound+'\n').encode('ascii')
    if len(data)>20:raise ValueError('Comando sonido largo')
    await asyncio.wait_for(client.write_gatt_char(characteristic,data,response=True),timeout=5)
