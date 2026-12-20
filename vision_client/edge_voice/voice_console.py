"""Recognize voice moves; submit to the printer only when the bridge scope is all."""
import argparse,json,os,time,urllib.request
from pathlib import Path
from dotenv import dotenv_values
import serial
from voice_command import VoiceCommand

def validate(move):
    import chess
    config=dotenv_values(Path(__file__).resolve().parents[1]/'server'/'.env')
    token=config.get('VISION_TOKEN','')
    req=urllib.request.Request('http://127.0.0.1:8001/api/state',headers={'X-Magic-Token':token})
    with urllib.request.urlopen(req,timeout=2) as r:s=json.load(r)
    board=chess.Board(s['fen'])
    possibilities=[m for m in board.legal_moves if m.uci()[:4]==move]
    if len(possibilities)>1:return 'Coronacion: elige pieza en la interfaz (no ejecutado)'
    if not possibilities:return 'Ilegal en la posicion actual'
    selected=possibilities[0]
    if config.get('VISION_PRINTER_MOVE_SCOPE','expected_only').strip().lower()!='all':
        return f'Legal: {board.san(selected)}. Solo propuesta: VISION_PRINTER_MOVE_SCOPE no es all.'
    if not config.get('VISION_PRINTER_BRIDGE_URL','').strip():
        return f'Legal: {board.san(selected)}. Puente desactivado; no se ha enviado.'
    if not config.get('VISION_PRINTER_BRIDGE_TOKEN','').strip():
        return f'Legal: {board.san(selected)}. Falta VISION_PRINTER_BRIDGE_TOKEN; no se ha enviado.'
    payload=json.dumps({'uci':selected.uci()}).encode('utf-8')
    submit=urllib.request.Request(
        'http://127.0.0.1:8001/api/voice/move',
        data=payload,
        headers={'X-Magic-Token':token,'Content-Type':'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(submit,timeout=5) as r:result=json.load(r)
    return f'Legal: {board.san(selected)}. Voz enviada a impresora; estado: {result.get("printer_bridge",{}).get("state","queued")}.'

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--port',required=True);p.add_argument('--no-server',action='store_true');a=p.parse_args();parser=VoiceCommand()
    with serial.Serial(a.port,115200,timeout=.5) as port:
        time.sleep(2);print('Una palabra cada vez. alfa/uno/... confirmar. Escribe q para salir.')
        while input('Enter para escuchar 1.5 s (q salir): ').strip()!='q':
            port.reset_input_buffer();port.write(b'r');print('Habla AHORA.',flush=True)
            end=time.monotonic()+8
            while time.monotonic()<end:
                line=port.readline().decode(errors='replace').strip()
                if not line.startswith('VOICE|'):
                    if line:print(line)
                    continue
                try:_,label,prob,ms=line.split('|');status,move=parser.feed(label,float(prob))
                except ValueError:continue
                print(line,status,move or '')
                if move and not a.no_server:
                    try:print(validate(move))
                    except Exception as exc:print('Validacion no disponible:',exc)
                break
            else:print('No se recibio VOICE. Comprueba el firmware.')
