"""BLE discovery by service as well as advertised name, not a volatile MAC."""
import asyncio
from ble_protocol import display_chunks


def matches_role(device, adv, name, service):
    names={(getattr(device,'name',None) or '').casefold(),
           (getattr(adv,'local_name',None) or '').casefold()}
    services={s.lower() for s in (getattr(adv,'service_uuids',None) or [])}
    return service.lower() in services or name.casefold() in names


def candidates(observations, name, service, address=None):
    """Use exact configured identity if pinned. Never silently pick a neighbor."""
    found={}
    for device,adv in observations:
        if address:
            if device.address.casefold()!=address.strip().casefold():continue
        elif not matches_role(device,adv,name,service):continue
        found[device.address.casefold()]=device
    return list(found.values())


def select_device(observations, name, service, address=None):
    found=candidates(observations,name,service,address)
    if not found:
        suffix=f' (direccion fijada {address}; vacia el ajuste para deteccion automatica)' if address else ' (comprueba alimentacion, otros clientes BLE y firmware)'
        raise RuntimeError('No se encuentra '+name+suffix)
    if len(found)>1:
        raise RuntimeError(f'Hay varios {name}: '+', '.join(d.address for d in found)+'. Fija la direccion del tuyo en Ajustes.')
    return found[0]


async def scan(timeout=10):
    # Import lazily so discovery policy can be unit tested without a radio.
    from bleak import BleakScanner
    return list((await BleakScanner.discover(timeout=timeout,return_adv=True)).values())


async def find(name, service, address=None):
    # Collect a complete window; Windows may initially report only a UUID.
    # An unpinned role must be unique rather than "first device wins".
    return select_device(await scan(),name,service,address)


async def send_display(client, characteristic, frame):
    for chunk in display_chunks(frame):
        await asyncio.wait_for(client.write_gatt_char(characteristic,chunk,response=True),timeout=5)
        await asyncio.sleep(.035) # give ArduinoBLE polling time between small writes


async def send_sound(client,characteristic,sound):
    data=('SOUND|'+sound+'\n').encode('ascii')
    if len(data)>20:raise ValueError('Comando sonido largo')
    await asyncio.wait_for(client.write_gatt_char(characteristic,data,response=True),timeout=5)
