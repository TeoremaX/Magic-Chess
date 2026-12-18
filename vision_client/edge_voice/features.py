"""Log-Mel features shared with voice_features.h. Input PCM16 1.5 s @ 16 kHz."""
import numpy as np
from dataset_store import RATE,SAMPLES
NFFT=512
FRAMES=48
MELS=24
HOP=(SAMPLES-NFFT)//(FRAMES-1)
POOL=3
INPUT=(FRAMES//POOL)*MELS
HANN=.5-.5*np.cos(2*np.pi*np.arange(NFFT)/(NFFT-1))
mel=lambda hz:2595*np.log10(1+hz/700)
hz=lambda m:700*(10**(m/2595)-1)
EDGES=hz(np.linspace(mel(80),mel(7600),MELS+2))
FREQ=np.arange(NFFT//2+1)*RATE/NFFT
FILTER=np.stack([np.maximum(0,np.minimum((FREQ-a)/(b-a),(c-FREQ)/(c-b))) for a,b,c in zip(EDGES[:-2],EDGES[1:-1],EDGES[2:])])
def extract(pcm):
    x=np.asarray(pcm,dtype=np.float32)/32768.0
    if x.shape!=(SAMPLES,):raise ValueError('Audio de 24000 muestras requerido')
    frames=np.stack([x[i*HOP:i*HOP+NFFT] for i in range(FRAMES)])
    frames=(frames-frames.mean(axis=1,keepdims=True))*HANN
    power=np.abs(np.fft.rfft(frames,axis=1))**2/(NFFT*NFFT)
    return np.log10(1e-8+power@FILTER.T).reshape(FRAMES//POOL,POOL,MELS).mean(axis=1).reshape(-1).astype(np.float32)
