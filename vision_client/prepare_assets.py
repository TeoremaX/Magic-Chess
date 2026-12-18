"""Install reproducible runtime assets into this checkout, never another project."""
import argparse,hashlib,os,shutil,tempfile,zipfile
from pathlib import Path
import requests
from dotenv import set_key
ROOT=Path(__file__).resolve().parent
MODEL_URL="https://huggingface.co/PBatch23888/chesscam-mobilenetv4/resolve/32f77664af84a98363d0b6e9988ebb3535fe59c2/chesscam-mobilenetv4-320-v5-cal-fp16.tflite"
MODEL_SHA="3cff3a3fb69d2143551b17987d9cfbed1716346e3dc3cbd4973644010e9adf3d"
SF_URL="https://github.com/official-stockfish/Stockfish/releases/download/sf_17.1/stockfish-windows-x86-64.zip"
def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def download(url,dest,max_bytes,sha=None):
    dest.parent.mkdir(parents=True,exist_ok=True)
    part=dest.with_suffix(dest.suffix+'.part')
    try:
        with requests.get(url,stream=True,timeout=(15,120)) as r:
            r.raise_for_status(); n=0
            with part.open('wb') as f:
                for chunk in r.iter_content(256*1024):
                    if not chunk:continue
                    n+=len(chunk)
                    if n>max_bytes:raise ValueError('Descarga demasiado grande')
                    f.write(chunk)
        if sha and digest(part)!=sha:raise ValueError('SHA256 no coincide con modelo publicado')
        os.replace(part,dest)
    finally:part.unlink(missing_ok=True)
def model(local=None):
    path=ROOT/'web/public/models/chesscam.tflite';path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and digest(path)==MODEL_SHA:print('Modelo: SHA256 OK');return
    if local:
        source=Path(local)
        if not source.is_file() or digest(source)!=MODEL_SHA:raise ValueError('El modelo que has indicado no coincide con el modelo fijado')
        if source.resolve()!=path.resolve():shutil.copy2(source,path)
    else:
        print('Descargando modelo ChessCam fijado (22 MB)...',flush=True)
        download(MODEL_URL,path,30_000_000,MODEL_SHA)
    print('Modelo: SHA256 OK')
def stockfish():
    directory=ROOT/'tools/stockfish';exe=directory/'stockfish.exe'
    if not exe.is_file():
        directory.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'stockfish.zip'
            print('Descargando Stockfish 17.1 Windows x86-64...',flush=True)
            download(SF_URL,archive,90_000_000)
            with zipfile.ZipFile(archive) as z:
                options=[i for i in z.infolist() if Path(i.filename).name=='stockfish-windows-x86-64.exe']
                if len(options)!=1 or options[0].file_size>150_000_000:raise ValueError('Ejecutable no encontrado en ZIP oficial')
                with z.open(options[0]) as src,exe.with_suffix('.part').open('wb') as dst:shutil.copyfileobj(src,dst)
                os.replace(exe.with_suffix('.part'),exe)
                for i in z.infolist():
                    if Path(i.filename).name in ('Copying.txt','COPYING','LICENSE','README.md','AUTHORS'):
                        (directory/Path(i.filename).name).write_bytes(z.read(i))
    env=ROOT/'server/.env'
    if not env.is_file():raise ValueError('Ejecuta setup.ps1 primero')
    set_key(str(env),'VISION_STOCKFISH','../tools/stockfish/stockfish.exe')
    print('Stockfish dentro del repositorio (archivo local ignorado por Git)')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--model-file');p.add_argument('--skip-stockfish',action='store_true');p.add_argument('--stockfish-only',action='store_true');a=p.parse_args()
    if not a.stockfish_only:model(a.model_file)
    if not a.skip_stockfish:
        if os.name!='nt':raise SystemExit('Stockfish automatico configurado para Windows; usa --skip-stockfish en Linux.')
        stockfish()
