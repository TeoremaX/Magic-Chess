"""Capture from the actual microphone, using voice_pdm_test.ino over USB."""
import argparse,time
import serial
from dataset_store import LABELS,SPEAKERS,save,wav_bytes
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
        time.sleep(2)
        for i in range(a.count):
            input(f'{a.label} · {i+1}/{a.count}. Enter para grabar 1.5 s (participante de acuerdo).')
            print('Habla AHORA.',flush=True);raw=capture(p)
            import array,math
            samples=array.array('h',raw[44:]);rms=math.sqrt(sum(v*v for v in samples)/len(samples))
            print('RMS:',round(rms,1))
            if input('Guardar? [s/N] ').strip().lower()=='s':print(save(raw,a.speaker,a.label,'nrf52840')['path'])
