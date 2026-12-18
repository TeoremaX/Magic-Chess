"""Small binary encoder event; display uses the existing MC2 line protocol."""
import struct,math,time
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

def live_input(event,now=None):
    """Bridge and local game server run on same PC. Legacy inputs may lack timestamp."""
    t=event.get('bridge_event_time')
    if t is None:return True
    if isinstance(t,bool) or not isinstance(t,(int,float)) or not math.isfinite(t):return False
    return -.5<=(time.time() if now is None else now)-t<=1.5

class EncoderSequence:
    """Track one session, reject duplicate/out-of-order inputs and report gaps."""
    def __init__(self):self.boot=None;self.seq=None
    def accept(self,event):
        boot,seq=event['id'].split('-');seq=int(seq)
        if boot!=self.boot or self.seq is None:
            self.boot,self.seq=boot,seq;return True,0
        delta=(seq-self.seq)&0xffffffff
        if delta==0 or delta>=0x80000000:return False,0
        gap=delta-1
        if seq<self.seq:gap=max(0,gap-1) # sequence zero is skipped
        self.seq=seq;return True,gap

def display_chunks(frame):
    # Starting newline discards an unfinished frame from a previous write.
    raw=b'\n'+frame.strip().encode('ascii')+b'\n'
    if len(raw)>242:raise ValueError('frame demasiado largo')
    return [raw[i:i+20] for i in range(0,len(raw),20)]
