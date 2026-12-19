"""Audit all labelled audio locally; create a clean, reversible training snapshot.
No quota-based truncation, no deletion/overwrite of original recordings.
"""
import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from dataset_store import DATA, FIELDS, LABELS, RATE, SAMPLES, SPEAKERS, rows, validate_wav

HERE = Path(__file__).resolve().parent
SPLITS = ('train', 'validation', 'test')
def table(path, items, fields):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(items)

def audit(root, destination=None, exclude=()):
    """Keep every valid unique recording, regardless of quotas or participant.
    Ambiguous duplicate metadata and unusable speech are excluded only in the copy.
    Low-volume/clipping warnings do not exclude an audio automatically.
    """
    root = Path(root).resolve()
    if not (root/'manifest.csv').is_file():
        raise ValueError('No se encuentra manifest.csv en '+str(root))
    dest = Path(destination).resolve() if destination else None
    if dest and (dest.exists() or dest==root or dest.is_relative_to(root) or root.is_relative_to(dest)):
        raise ValueError('El destino debe ser una carpeta nueva, separada del dataset original')
    manual = set(exclude)
    manifest_rows = rows(root)
    if not manifest_rows:
        raise ValueError('Dataset vacío')
    unknown = manual - {r.get('path') for r in manifest_rows}
    if unknown:
        raise ValueError('Exclusión manual no encontrada en manifest: '+', '.join(sorted(unknown)))
    entries=[];groups=defaultdict(list);referenced=set()
    original_by_speaker=Counter()
    for r in manifest_rows:
        e=dict(r);e['status']='';e['reason']='';e['warning']='';e['clean_path']=''
        entries.append(e)
        if r.get('speaker') in SPEAKERS:original_by_speaker[r['speaker']]+=1
        try:
            rawpath=r.get('path','')
            path=(root/rawpath).resolve()
            if not rawpath or Path(rawpath).is_absolute() or not path.is_relative_to(root):
                raise ValueError('Ruta fuera del dataset')
            referenced.add(path)
            s,l,part=r.get('speaker'),r.get('label'),r.get('split')
            source=r.get('source') or 'pc'  # legacy PC recordings
            if s not in SPEAKERS or l not in LABELS or SPEAKERS[s]!=part or source not in ('pc','nrf52840'):
                raise ValueError('Metadatos o partición inválidos')
            if r.get('sample_rate') not in ('',None,str(RATE)) or r.get('samples') not in ('',None,str(SAMPLES)):
                raise ValueError('Metadatos de frecuencia o duración incompatibles')
            if rawpath in manual:
                e.update(status='excluded',reason='manual')
                continue
            pcm=validate_wav(path.read_bytes())
            digest=hashlib.sha256(pcm).hexdigest()
            x=np.frombuffer(pcm,dtype='<i2').astype(np.int32)
            rms=float(np.sqrt(np.mean(x.astype(np.float64)**2)))
            peak=int(np.max(np.abs(x)))
            clip=float(np.mean(np.abs(x)>=32760))
            warning=[]
            if l!='ruido' and rms<.005*32768:warning.append('volumen_bajo')
            if clip>=.01:warning.append('saturacion')
            e.update(source=source,sample_rate=RATE,samples=SAMPLES,
                     rms=round(rms,3),peak=peak,clip_fraction=round(clip,6),
                     sha256_pcm=digest,warning=';'.join(warning))
            if l!='ruido' and int(x.min())==int(x.max()):
                e.update(status='excluded',reason='voz_sin_variacion')
                continue
            groups[digest].append(e)
        except (OSError,ValueError,TypeError) as exc:
            e.update(status='excluded',reason='invalido',warning=str(exc))
    # Never choose a label/source or speaker by guessing when identical audio
    # claims different metadata. Exclude all such entries to prevent leakage.
    for digest,group in groups.items():
        identities={(e['speaker'],e['label'],e['split'],e['source']) for e in group}
        if len(identities)!=1:
            for e in group:e.update(status='excluded',reason='conflicto_pcm')
            continue
        first=group[0]
        first.update(status='kept',clean_path=f"{first['split']}/{first['label']}/{first['speaker']}_{digest}.wav")
        for e in group[1:]:e.update(status='excluded',reason='duplicado_exacto')
    kept=[e for e in entries if e['status']=='kept']
    # Flag strong level differences within the same speaker, label and sensor;
    # small groups lack enough observations for a robust comparison. Do not
    # truncate unusual (but potentially useful) unique recordings.
    level_groups=defaultdict(list)
    for e in kept:
        if e['label']!='ruido':level_groups[e['speaker'],e['label'],e['source']].append(e)
    for group in level_groups.values():
        if len(group)<6:continue
        levels=20*np.log10(np.maximum([e['rms'] for e in group],1)/32768)
        med=float(np.median(levels));mad=float(np.median(np.abs(levels-med)))
        limit=max(12.,4*1.4826*mad)
        for e,level in zip(group,levels):
            if abs(level-med)>limit:
                e['warning']=';'.join(filter(None,[e['warning'],'nivel_atipico']))
    count=Counter((e['speaker'],e['label']) for e in kept)
    source_counts=Counter((e['speaker'],e['label'],e['source']) for e in kept)
    matrix=[dict(speaker=s,split=SPEAKERS[s],label=l,total=count[s,l],
                 pc=source_counts[s,l,'pc'],nrf52840=source_counts[s,l,'nrf52840'])
            for s in SPEAKERS for l in LABELS]
    # The default trainer uses mixed train and Sense-only validation/test.
    eligible=[e for e in kept if e['split']=='train' or e['source']=='nrf52840']
    per_split={p:[e for e in eligible if e['split']==p] for p in SPLITS}
    missing={}
    for p,items in per_split.items():
        c=Counter(e['label'] for e in items)
        needed=2 if p=='train' else 1
        missing[p]=[label for label in LABELS if c[label]<needed]
    orphans=sorted(str(p.relative_to(root)) for p in root.rglob('*.wav') if p.is_file() and p.resolve() not in referenced)
    summary=dict(original_rows=len(entries),kept_rows=len(kept),
        excluded_rows=len(entries)-len(kept),
        excluded_reasons=dict(Counter(e['reason'] for e in entries if e['status']=='excluded')),
        quality_flags=dict(Counter(w for e in kept for w in e.get('warning','').split(';') if w)),
        original_by_speaker=dict(original_by_speaker),
        kept_by_speaker=dict(Counter(e['speaker'] for e in kept)),
        kept_by_split=dict(Counter(e['split'] for e in kept)),
        eligible_default_training=dict((p,len(items)) for p,items in per_split.items()),
        missing_or_insufficient_default=missing,
        unlisted_wav_count=len(orphans),unlisted_wavs=orphans,
        no_quota_truncation=True,originals_unchanged=True)
    if dest:
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=Path(tempfile.mkdtemp(prefix='.audit-',dir=dest.parent))
        try:
            clean=[]
            for e in kept:
                path=(root/e['path']).resolve()
                raw=path.read_bytes()
                if hashlib.sha256(validate_wav(raw)).hexdigest()!=e['sha256_pcm']:
                    raise ValueError('Un audio cambió durante la auditoría; cierra el grabador y repite')
                new=tmp/e['clean_path']
                new.parent.mkdir(parents=True,exist_ok=True);new.write_bytes(raw)
                row={k:e.get(k,'') for k in FIELDS};row['path']=e['clean_path'];clean.append(row)
            table(tmp/'manifest.csv',clean,FIELDS)
            table(tmp/'audit_samples.csv',entries,FIELDS+['status','reason','warning','rms','peak','clip_fraction','sha256_pcm','clean_path'])
            table(tmp/'counts_by_speaker_class.csv',matrix,['speaker','split','label','total','pc','nrf52840'])
            (tmp/'audit_report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
            if dest.exists():raise ValueError('El destino ya existe; no se sobrescribe')
            tmp.rename(dest)
        finally:
            if tmp.exists():shutil.rmtree(tmp)
    return summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',type=Path,default=DATA)
    parser.add_argument('--output',type=Path,help='Nueva carpeta de copia depurada, por ejemplo results/dataset_depurado')
    parser.add_argument('--exclude',type=Path,help='Opcional: TXT de rutas relativas del manifest, una por línea, revisadas y excluidas manualmente')
    args=parser.parse_args()
    excluded=([x.strip() for x in args.exclude.read_text(encoding='utf-8-sig').splitlines() if x.strip()] if args.exclude else [])
    result=audit(args.dataset,args.output,excluded)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.output:print('Copia depurada e informes:',args.output.resolve())
    else:print('Solo diagnóstico: ningún archivo modificado. Usa --output para crear una copia.')
    if any(result['missing_or_insufficient_default'].values()):
        print('AVISO: faltan muestras válidas para el entrenamiento completo por defecto.')
if __name__=='__main__':main()
