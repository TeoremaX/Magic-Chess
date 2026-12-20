"""Prototype: recognizes coordinates and checks legal moves, never executes them."""
import argparse,csv,json,time,urllib.request
from datetime import datetime
from pathlib import Path
from dotenv import dotenv_values
import serial
from voice_command import VoiceCommand
from dataset_store import LABELS

def validate(move):
    import chess
    token=dotenv_values(Path(__file__).resolve().parents[1]/'server'/'.env').get('VISION_TOKEN','')
    req=urllib.request.Request('http://127.0.0.1:8001/api/state',headers={'X-Magic-Token':token})
    with urllib.request.urlopen(req,timeout=2) as r:s=json.load(r)
    board=chess.Board(s['fen'])
    possibilities=[m for m in board.legal_moves if m.uci()[:4]==move]
    if len(possibilities)>1:return 'Coronacion: elige pieza en la interfaz (no ejecutado)'
    if not possibilities:return 'Ilegal en la posicion actual'
    return f'Legal: {board.san(possibilities[0])}. Solo propuesta: no mueve motores ni modifica estado.'

def word_result(label,expected=''):
    outcome='RECHAZADA' if label in ('ruido','desconocido') else 'RECONOCIDA'
    if expected:outcome+=' | esperado: '+expected+(' | OK' if expected==label else ' | FALLO')
    return outcome

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--port',required=True);p.add_argument('--no-server',action='store_true')
    p.add_argument('--words',action='store_true',help='Prueba independiente. No reconstruye jugadas.')
    a=p.parse_args()
    # The firmware already enforces its validation-calibrated threshold.
    parser=VoiceCommand(min_confidence=0)
    log=[]
    try:
        with serial.Serial(a.port,115200,timeout=.5) as port:
            time.sleep(2)
            print('Prueba de palabras independientes; q salir.' if a.words else 'Una palabra cada vez. alfa/uno/... confirmar. Escribe q para salir.')
            while True:
                prompt='Enter para probar, o escribe clase esperada (q salir): ' if a.words else 'Enter para escuchar 1.5 s (q salir): '
                expected=input(prompt).strip().lower()
                if expected=='q':break
                if a.words and expected and expected not in LABELS:
                    print('Clase esperada no valida. Usa:',', '.join(LABELS));continue
                port.reset_input_buffer();port.write(b'r');print('Habla AHORA.',flush=True)
                end=time.monotonic()+8;diag=''
                while time.monotonic()<end:
                    line=port.readline().decode(errors='replace').strip()
                    if line.startswith('MCWAV'):
                        raise RuntimeError('Firmware de grabacion cargado; sube voice_tinyml.ino.')
                    if line.startswith('VOICE_DIAG|'):diag=line;print(line);continue
                    if not line.startswith('VOICE|'):
                        if line:print(line)
                        continue
                    try:_,label,prob,ms=line.split('|');prob=float(prob)
                    except ValueError:continue
                    if a.words:
                        print(line,word_result(label,expected))
                        if expected:log.append(dict(expected=expected,predicted=label,confidence=prob,ms=ms,correct=int(label==expected),diagnostic=diag))
                    else:
                        status,move=parser.feed(label,prob);print(line,status,move or '')
                        if move and not a.no_server:
                            try:print(validate(move))
                            except Exception as exc:print('Validacion no disponible:',exc)
                    break
                else:print('No se recibio VOICE. Comprueba el firmware.')
    except KeyboardInterrupt:pass
    finally:
        if log:
            out=Path(__file__).resolve().parent/'results'/('live_words_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.csv')
            out.parent.mkdir(exist_ok=True)
            with out.open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=list(log[0]));w.writeheader();w.writerows(log)
            print('Pruebas etiquetadas:',len(log),'| correctas:',sum(r['correct'] for r in log),'| CSV:',out)
if __name__=='__main__':main()
