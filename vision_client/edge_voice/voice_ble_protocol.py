"""One 19-byte reply, no raw audio over radio. Request IDs prevent stale responses."""
import struct
try:
    from .dataset_store import LABELS
except ImportError:
    from dataset_store import LABELS
NAME='MCVoice'
SERVICE='b8070200-9f4d-45cd-a24c-9a58b99b1100'
COMMAND='b8070201-9f4d-45cd-a24c-9a58b99b1100'
RESULT='b8070202-9f4d-45cd-a24c-9a58b99b1100'
PACKET=struct.Struct('<2sBBIBHHHHH')
def command(op,request):
    if op not in ('r','s','g') or not 1<=request<=0xffffffff:raise ValueError('Comando no valido')
    return struct.pack('<cI',op.encode(),request)
def decode(data):
    if len(data)!=PACKET.size:return None
    magic,kind,flags,request,code,conf,ms,rms,peak,samples=PACKET.unpack(data)
    if magic!=b'V\x01' or kind not in range(5) or flags&~3 or conf>1000 or samples>24000:return None
    if kind==2 and (code>=len(LABELS) or samples!=24000 or flags!=3):return None
    if kind==1 and (samples!=24000 or not flags&1):return None
    if kind==4 and (samples!=0 or not flags&1 or request==0):return None
    return dict(kind=kind,request=request,guided=kind==0 and code==1,pdm=bool(flags&1),model=bool(flags&2),
                label=LABELS[code] if kind==2 else None,error=code if kind==3 else None,
                confidence=conf/1000,ms=ms,rms=rms,peak=peak,samples=samples)


def capture_duration(event,default=3.0):
    """Duration announced by health or start ACK, compatible with old 3 s ACKs.
    Result ms is inference time, never a capture duration.
    """
    if event.get('kind')==0 and not event.get('guided'):return 1.5
    if event.get('kind') in (0,4):
        ms=event.get('ms',0)
        if isinstance(ms,int) and 1500<=ms<=5000:return ms/1000
    return default
