"""Small binary encoder event; display uses the existing MC2 line protocol."""
import struct
DISPLAY_NAME='MagicChessDisplay'
DISPLAY_SVC='6e400001-b5a3-f393-e0a9-e50e24dcca9e'
DISPLAY_RX='6e400002-b5a3-f393-e0a9-e50e24dcca9e'
ENCODER_NAME='MagicChessEncoder'
ENCODER_SVC='b8070100-9f4d-45cd-a24c-9a58b99b1100'
ENCODER_RX='b8070101-9f4d-45cd-a24c-9a58b99b1100'
ENCODER_TX='b8070102-9f4d-45cd-a24c-9a58b99b1100'

def decode_event(data):
    if len(data)!=12: return None
    magic,typ,delta,boot,seq=struct.unpack('<2sBbII',data)
    if magic!=b'MC' or seq==0: return None
    if (typ,delta) not in ((1,0),(2,-1),(2,1)):return None
    return dict(event_type='confirm' if typ==1 else 'rotate',delta=delta,id=f'{boot:08x}-{seq}')

def display_chunks(frame):
    # Starting newline discards an unfinished frame from a previous write.
    raw=b'\n'+frame.strip().encode('ascii')+b'\n'
    if len(raw)>242:raise ValueError('frame demasiado largo')
    return [raw[i:i+20] for i in range(0,len(raw),20)]
