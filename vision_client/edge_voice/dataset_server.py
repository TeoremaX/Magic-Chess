from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,Response
from pathlib import Path
from pydantic import BaseModel
from dataset_store import LABELS,SPEAKERS,counts,target,save,counts_by_source
from serial_mic import SerialMic

app=FastAPI(title='Magic Chess · Dataset de voz')
UI=Path(__file__).with_name('ui')
mic=SerialMic()
def local(request):
    if request.headers.get('origin') not in (None,'http://127.0.0.1:8002','http://localhost:8002'):
        raise HTTPException(403,'Origen no autorizado')
@app.get('/')
def home():return FileResponse(UI/'index.html')
@app.get('/api/config')
def config():return dict(labels=LABELS,speakers=SPEAKERS,targets={l:target(l) for l in LABELS},counts=counts(),nrf_counts=counts_by_source('nrf52840'),pc_counts=counts_by_source('pc'))
@app.post('/api/record')
async def record(request:Request,speaker:str,label:str,source:str='pc'):
    local(request);data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>60000:raise HTTPException(413,'Audio demasiado grande')
    try:r=save(bytes(data),speaker,label,source)
    except ValueError as e:raise HTTPException(400,str(e))
    return {'saved':r,'counts':counts(),'nrf_counts':counts_by_source('nrf52840'),'pc_counts':counts_by_source('pc')}
class Port(BaseModel):
    device:str
@app.get('/api/nrf/ports')
def ports(request:Request):
    local(request);return {'ports':mic.ports(),'connected':mic.device()}
@app.post('/api/nrf/connect')
def connect(req:Port,request:Request):
    local(request)
    try:mic.connect(req.device);return {'connected':mic.device()}
    except Exception as e:raise HTTPException(409,f'No se pudo abrir el puerto: {e}')
@app.post('/api/nrf/disconnect')
def disconnect(request:Request):
    local(request);mic.disconnect();return {'connected':None}
@app.post('/api/nrf/capture')
def capture(request:Request):
    local(request)
    try:return Response(mic.record(),media_type='audio/wav')
    except Exception as e:raise HTTPException(409,str(e))
@app.on_event('shutdown')
def shutdown():mic.disconnect()
