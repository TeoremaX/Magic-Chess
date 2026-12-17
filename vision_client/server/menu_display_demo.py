"""Non-destructive display mock: does not contact the game server."""
import asyncio,argparse
from bleak import BleakClient
from ble_common import find,send_display
from ble_protocol import DISPLAY_NAME,DISPLAY_SVC,DISPLAY_RX
from hardware_menu import Menu,menu_frame
async def main(address):
    device=await find(DISPLAY_NAME,DISPLAY_SVC,address)
    menu=Menu();menu.open({'revision':0,'mode':'local','match':{}})
    async with BleakClient(device,timeout=15) as client:
        for i in range(5):
            menu.idx=i
            msg=menu_frame(menu.view())
            print(msg.strip(),flush=True)
            for _ in range(3):
                await send_display(client,DISPLAY_RX,msg);await asyncio.sleep(1)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--address');a=p.parse_args();asyncio.run(main(a.address))
