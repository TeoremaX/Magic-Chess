"""Capture from the actual microphone, using voice_pdm_test.ino over USB."""
import argparse,time,re
import serial
from dataset_store import LABELS,SPEAKERS,save,wav_bytes
def wait_ready(p,timeout=18):
    """Wait for actual samples and the recorder protocol, not just USB enumeration."""
    p.reset_input_buffer()
    p.write(b's')
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        line=p.readline().strip()
        if line.startswith(b'PDM ERROR'):raise RuntimeError(line.decode(errors='replace'))
        if line.startswith(b'PDM OK') and b'formato=MCWAV' in line:
            m=re.search(rb'muestras=(\d+)',line)
            if m and int(m.group(1))>0:return
    raise RuntimeError('No se recibio PDM OK con muestras y formato MCWAV. Carga voice_pdm_test.ino y comprueba el microfono.')
def capture(p):
    p.reset_input_buffer();p.write(b'r')
    end=time.monotonic()+6
    while time.monotonic()<end:
        line=p.readline().strip()
        if line.startswith(b'PDM ERROR') or b'TIMEOUT' in line:raise RuntimeError(line.decode())
        if line==b'MCWAV 48000':break
    else:raise RuntimeError('No se recibio MCWAV. Comprueba sketch y puerto.')
    pcm=bytearray();end=time.monotonic()+9
    while len(pcm)<48000 and time.monotonic()<end:pcm.extend(p.read(48000-len(pcm)))
    return wav_bytes(bytes(pcm))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--port',required=True);a.add_argument('--speaker',choices=SPEAKERS,required=True);a.add_argument('--label',choices=LABELS,required=True);a.add_argument('--count',type=int,default=10);a=a.parse_args()
    with serial.Serial(a.port,115200,timeout=.5) as p:
        wait_ready(p)
        for i in range(a.count):
            input(f'{a.label} · {i+1}/{a.count}. Enter para grabar 1.5 s (participante de acuerdo).')
            print('Habla AHORA.',flush=True);raw=capture(p)
            import array,math
            samples=array.array('h',raw[44:]);rms=math.sqrt(sum(v*v for v in samples)/len(samples))
            print('RMS:',round(rms,1))
            if input('Guardar? [s/N] ').strip().lower()=='s':print(save(raw,a.speaker,a.label,'nrf52840')['path'])
