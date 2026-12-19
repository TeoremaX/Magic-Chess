"""Gain-robust, time-aligned log-mel features for the small temporal CNN."""
import numpy as np
from features import NFFT, FRAMES, MELS, HOP, HANN, FILTER
from dataset_store import SAMPLES

STEPS = 32

def extract(pcm):
    x = np.asarray(pcm, np.float32) / 32768
    if x.shape != (SAMPLES,):
        raise ValueError('Audio de 24000 muestras requerido')
    frames = np.stack([x[i*HOP:i*HOP+NFFT] for i in range(FRAMES)])
    frames = (frames - frames.mean(1, keepdims=True)) * HANN
    power = (np.abs(np.fft.rfft(frames, axis=1))**2 / NFFT**2) @ FILTER.T
    peak = float(power.max())
    if peak < 1e-14:
        return np.zeros((STEPS, MELS), np.float32)
    energy = power.sum(1)
    active = np.flatnonzero(energy >= .035 * energy.max())
    start = max(0, int(active[0])-2)
    end = min(FRAMES-1, int(active[-1])+2)
    # A short impulse must not be stretched into an entire spoken command.
    if end-start < 8:
        start = min(max(0,(start+end)//2-4),FRAMES-9)
        end = start+8
    mel = (np.log10(np.maximum(power/peak, 1e-6))+6)/6
    pos = np.linspace(start, end, STEPS)
    i = pos.astype(np.int32)
    j = np.minimum(i+1, FRAMES-1)
    frac = (pos-i)[:,None]
    return (mel[i]*(1-frac)+mel[j]*frac).astype(np.float32)
