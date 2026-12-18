from dataset_store import DATA,rows
import zipfile
from pathlib import Path
if not rows():raise SystemExit('No hay grabaciones reales todavia.')
out=Path(__file__).with_name('dataset_magic_chess.zip')
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    z.write(DATA/'manifest.csv','manifest.csv')
    for row in rows():
        p=DATA/row['path'];z.write(p,row['path'])
print(out, len(rows()),'audios')
