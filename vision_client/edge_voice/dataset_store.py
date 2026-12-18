"""Private, local dataset. No uploads to third-party services."""
import csv, io, json, re, threading, uuid, wave
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'dataset'
RATE=16000
SAMPLES=24000
FILES=['alfa','bravo','charlie','delta','eco','foxtrot','golf','hotel']
RANKS=['uno','dos','tres','cuatro','cinco','seis','siete','ocho']
LABELS=FILES+RANKS+['confirmar','cancelar','ruido','desconocido']
PILOT=['alfa','uno','confirmar','cancelar','ruido','desconocido']
SPEAKERS={f'P{i:02}': ('train' if i<=4 else 'validation' if i==5 else 'test') for i in range(1,7)}
FIELDS=['path','label','speaker','split','source','sample_rate','samples','created_utc']
LOCK=threading.RLock()

# Preserve all original identities and partitions. Collection quotas are not
# maximums and do not filter out existing training audio.
CORE_SPEAKERS=('P01','P02','P05','P06')
NEGATIVES=('ruido','desconocido')
DEFAULT_PLAN='doble'
PLANS={
    'doble':dict(name='Dos voces, más audios',people=2,word=10,negative=15,nrf_word=5,nrf_negative=8),
    'solo':dict(name='Una voz, concentrado',people=1,word=12,negative=20,nrf_word=6,nrf_negative=10),
    'compacto':dict(name='Dos voces, compacto',people=2,word=6,negative=10,nrf_word=2,nrf_negative=3),
}

def plan_mode(root=DATA):
    with LOCK:
        try:
            mode=json.loads((root/'collection_plan.json').read_text(encoding='utf-8')).get('mode')
            return mode if mode in PLANS else DEFAULT_PLAN
        except (OSError,ValueError,AttributeError,TypeError):
            return DEFAULT_PLAN

def set_collection_plan(mode,root=DATA):
    if mode not in PLANS:raise ValueError('Plan de recogida no válido')
    with LOCK:
        root.mkdir(parents=True,exist_ok=True)
        dst=root/'collection_plan.json'
        tmp=root/('.collection_plan_'+uuid.uuid4().hex+'.tmp')
        try:
            tmp.write_text(json.dumps({'mode':mode}),encoding='utf-8')
            tmp.replace(dst)
        finally:tmp.unlink(missing_ok=True)

def target(label,speaker='P01',mode=DEFAULT_PLAN):
    if SPEAKERS[speaker]!='train':return 5 if label in NEGATIVES else 3
    return PLANS[mode]['negative' if label in NEGATIVES else 'word']

def nrf_target(label,speaker,mode=DEFAULT_PLAN):
    if SPEAKERS[speaker]!='train':return target(label,speaker,mode)
    return PLANS[mode]['nrf_negative' if label in NEGATIVES else 'nrf_word']

def plan(root=DATA):
    mode=plan_mode(root);spec=PLANS[mode]
    with LOCK:
        total=counts(root);nrf=counts_by_source('nrf52840',root)
    def earned(p,l):
        required=nrf_target(l,p,mode);credit=min(required,nrf[p][l])
        return credit+min(target(l,p,mode)-required,total[p][l]-credit)
    # Choose the existing training participants with the most completed quota.
    # Preserve IDs and include all additional train speakers when training.
    ranked=sorted((p for p in SPEAKERS if SPEAKERS[p]=='train'),key=lambda p:(-sum(earned(p,l) for l in LABELS),p))
    options=[]
    for key,preset in PLANS.items():
        train_per=sum(target(l,'P01',key) for l in LABELS)
        evaluation=sum(target(l,'P05',key) for l in LABELS)
        options.append(dict(id=key,**preset,train_per=train_per,total=preset['people']*train_per+2*evaluation))
    return dict(collection_plan=mode,plan_options=options,core=ranked[:spec['people']]+['P05','P06'],
                targets={p:{l:target(l,p,mode) for l in LABELS} for p in SPEAKERS},
                nrf_targets={p:{l:nrf_target(l,p,mode) for l in LABELS} for p in SPEAKERS})


def validate_wav(raw):
    if len(raw)>60000:raise ValueError('Archivo demasiado grande')
    try:
        with wave.open(io.BytesIO(raw),'rb') as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes())!=(1,2,RATE,SAMPLES):
                raise ValueError('WAV obligatorio: mono, PCM16, 16000 Hz, 24000 muestras (1.5 s)')
            pcm=w.readframes(SAMPLES)
            if len(pcm)!=SAMPLES*2:raise ValueError('Audio incompleto')
    except (wave.Error,EOFError) as e:raise ValueError('WAV no valido') from e
    return pcm

def rows(root=DATA):
    p=root/'manifest.csv'
    if not p.exists():return []
    with p.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))

def save(raw,speaker,label,source='pc',root=DATA,created_utc=None):
    if speaker not in SPEAKERS or label not in LABELS or source not in ('pc','nrf52840'):
        raise ValueError('Participante, clase o fuente no validos')
    validate_wav(raw)
    split=SPEAKERS[speaker];rel=Path(split)/label/f'{speaker}_{uuid.uuid4().hex[:12]}.wav'
    path=root/rel
    row=dict(path=rel.as_posix(),label=label,speaker=speaker,split=split,source=source,
             sample_rate=RATE,samples=SAMPLES,created_utc=created_utc or datetime.now(timezone.utc).isoformat())
    with LOCK:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(raw)
        manifest=root/'manifest.csv';exists=manifest.exists()
        try:
            with manifest.open('a',encoding='utf-8',newline='') as f:
                out=csv.DictWriter(f,fieldnames=FIELDS)
                if not exists:out.writeheader()
                out.writerow(row)
        except Exception:path.unlink(missing_ok=True);raise
    return row

def counts(root=DATA):
    result={p:{l:0 for l in LABELS} for p in SPEAKERS}
    with LOCK:
        for r in rows(root):result[r['speaker']][r['label']]+=1
    return result

def wav_bytes(pcm):
    if len(pcm)!=SAMPLES*2:raise ValueError('PCM incompleto')
    f=io.BytesIO()
    with wave.open(f,'wb') as w:w.setparams((1,2,RATE,SAMPLES,'NONE','not compressed'));w.writeframes(pcm)
    return f.getvalue()

def counts_by_source(source,root=DATA):
    result={p:{l:0 for l in LABELS} for p in SPEAKERS}
    with LOCK:
        for r in rows(root):
            if r.get('source')==source:result[r['speaker']][r['label']]+=1
    return result
