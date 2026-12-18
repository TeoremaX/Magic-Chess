"""Non-destructive local migration of labelled WAV datasets. No network access."""
import argparse,hashlib
from pathlib import Path
from collections import Counter
from dataset_store import DATA,rows,save,validate_wav,SPEAKERS,LABELS

def records(root):
    for row in rows(root):
        try:
            path=(root/row['path']).resolve()
            if not path.is_relative_to(root.resolve()):raise ValueError('ruta fuera del dataset')
            if row['speaker'] not in SPEAKERS or row['label'] not in LABELS:raise ValueError('etiqueta/participante desconocido')
            if SPEAKERS[row['speaker']]!=row['split']:raise ValueError('particion distinta')
            source=row.get('source') or 'pc' # original PC-only manifests lacked source
            if source not in ('pc','nrf52840'):raise ValueError('fuente desconocida')
            raw=path.read_bytes();pcm=validate_wav(raw)
            yield row,source,raw,hashlib.sha256(pcm).digest(),None
        except (OSError,ValueError,KeyError) as exc:yield row,None,None,None,str(exc)
def migrate(source,dest=DATA,dry_run=False):
    source=Path(source).resolve();dest=Path(dest).resolve()
    if source==dest:raise ValueError('El dataset ya esta en su destino')
    if not (source/'manifest.csv').is_file():raise ValueError('No se encuentra manifest.csv en '+str(source))
    existing={}
    for row,src,raw,digest,error in records(dest):
        if error:raise ValueError('Dataset destino contiene una muestra invalida: '+error)
        existing.setdefault(digest,set()).add((row['speaker'],row['label'],src))
    stats=Counter()
    for row,src,raw,digest,error in records(source):
        if error:
            print('OMITIDO (origen intacto):',row.get('path'),error);stats['invalid']+=1;continue
        identity=(row['speaker'],row['label'],src)
        if digest in existing:
            if identity in existing[digest]:stats['duplicate']+=1
            else:
                print('OMITIDO, audio identico con metadatos distintos:',row.get('path'));stats['conflict']+=1
            continue
        if not dry_run:save(raw,*identity,root=dest,created_utc=row.get('created_utc'))
        existing[digest]={identity};stats['imported']+=1
    return dict(stats)
def discover(base=None):
    roots=[Path(base)] if base else [Path.home()/'Documents',Path.home()/'OneDrive'/'Documents',Path.home()/'OneDrive'/'Documentos']
    paths=set()
    for root in roots:
        for pattern in ('*magic*chess*/edge_voice/dataset/manifest.csv','*Magic*Chess*/vision_client/edge_voice/dataset/manifest.csv','*magic*chess*/*magic*chess*/edge_voice/dataset/manifest.csv'):
            paths.update(p.parent.resolve() for p in root.glob(pattern))
    return sorted(paths)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scan',action='store_true');p.add_argument('--from',dest='source',type=Path);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    print('Dataset actual:',DATA,'|',len(rows()),'registros')
    if a.scan:
        for d in discover():print(d,'|',len(rows(d)),'registros')
    if a.source:
        print('SIMULACION' if a.dry_run else 'IMPORTACION',migrate(a.source,dry_run=a.dry_run))
    elif not a.scan:p.error('usa --scan o --from RUTA')
if __name__=='__main__':main()
