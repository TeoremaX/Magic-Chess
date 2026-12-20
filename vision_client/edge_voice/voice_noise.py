"""Reproducible, training-only ambient noise / competing non-command speech mix.
The target remains dominant: this does not implement speaker identification.
"""
import numpy as np
NEG=('ruido','desconocido')

def mix(pcm,background,rng,snr_db):
    x=np.asarray(pcm,np.float64)/32768
    n=np.asarray(background,np.float64)/32768
    if n.shape!=x.shape:raise ValueError('Longitud de ruido incorrecta')
    # Rotate interferer relative to target; never change the target time axis.
    n=np.roll(n,int(rng.integers(len(n))));n-=n.mean()
    nr=np.sqrt(np.mean(n*n));xr=np.sqrt(np.mean(x*x))
    if nr<1e-5:
        n=rng.normal(0,1,len(x));nr=np.sqrt(np.mean(n*n))
    if xr<1e-5:return np.asarray(pcm,dtype=np.int16).copy()
    y=x+n*(xr/nr)*10**(-snr_db/20)
    # Uniform rescaling prevents artificial clipping without changing SNR.
    y/=max(1.,np.max(np.abs(y))*1.001)
    return np.clip(np.round(y*32768),-32768,32767).astype(np.int16)

def pools(items):
    return {l:[a[0] for a in items if a[1]==l] for l in NEG}

def choose(backgrounds,rng):
    # Balance ambient noise and unrelated speech, when present.
    groups=[g for g in backgrounds.values() if len(g)]
    if not groups:return None
    group=groups[int(rng.integers(len(groups)))]
    return group[int(rng.integers(len(group)))]

def stress_items(items,seed=701,snr_db=12):
    """Fixed secondary benchmark; interferers are exclusively from this split.
    Only command examples are mixed. Negative examples remain unchanged and
    still test activation rejection; real-room conditions need live tests.
    """
    rng=np.random.default_rng(seed);backgrounds=pools(items)
    out=[]
    for pcm,label,speaker,source in items:
        bg=choose(backgrounds,rng) if label not in NEG else None
        out.append((mix(pcm,bg,rng,snr_db) if bg is not None else pcm,label,speaker,source))
    return out
