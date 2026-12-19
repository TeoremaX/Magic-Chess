"""Export the selected local dataset (original or clean snapshot), no network."""
import argparse
import tempfile
import zipfile
from pathlib import Path
from dataset_store import DATA, rows, validate_wav
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',type=Path,default=DATA)
    p.add_argument('--output',type=Path,default=Path(__file__).with_name('dataset_magic_chess.zip'))
    a=p.parse_args();root=a.dataset.resolve();data=rows(root)
    if not data:raise SystemExit('No hay grabaciones reales todavia.')
    dst=a.output.resolve()
    if dst.is_relative_to(root) or dst.suffix.lower()!='.zip':raise ValueError('El ZIP debe estar fuera del dataset original y terminar en .zip')
    dst.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent,suffix='.tmp',delete=False) as f:tmp=Path(f.name)
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(root/'manifest.csv','manifest.csv')
            seen=set()
            for row in data:
                path=(root/row['path']).resolve()
                if not path.is_relative_to(root) or path in seen:raise ValueError('Ruta no válida o duplicada')
                validate_wav(path.read_bytes());z.write(path,path.relative_to(root).as_posix());seen.add(path)
        tmp.replace(dst)
    finally:tmp.unlink(missing_ok=True)
    print(dst,len(data),'audios')
if __name__=='__main__':main()
