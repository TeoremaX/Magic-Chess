"""Read-only projection of official server state; no MQTT/board mutations."""
from dataclasses import dataclass
import time


def board_info(s):
    import chess
    board = chess.Board()
    last_piece = '-'
    for uci in s.get('moves', []):
        move = chess.Move.from_uci(uci)
        piece = board.piece_at(move.from_square)
        last_piece = piece.symbol() if piece else '-'
        board.push(move)
    move = s.get('expected') or s.get('candidate') or s.get('last') or '----'
    kind = 'RIVAL' if s.get('expected') else 'PROPUESTA' if s.get('candidate') else 'ULTIMA'
    if kind != 'ULTIMA':
        try:
            p = board.piece_at(chess.Move.from_uci(move).from_square)
            piece = p.symbol() if p else '-'
        except ValueError:
            piece = '-'
    else:
        piece = last_piece
    return piece, move, kind, board.is_check(), board.is_checkmate()


def frame(s, rejected=False):
    piece, move, kind, check, mate = board_info(s)
    if s.get('fault'): status = 'ERROR'
    elif s.get('outcome'): status = 'MATE' if mate else 'FIN PARTIDA'
    elif rejected: status = 'RECHAZADA'
    elif ((s.get('robot') or {}).get('pending') or {}).get('phase') in ('home','moving','complete'): status = 'IMPRESORA'
    elif s.get('sending'): status = 'ENVIANDO'
    elif s.get('mode')=='azure' and not (s.get('match') or {}).get('game'): status = 'BUSCANDO RIVAL'
    elif (s.get('robot') or {}).get('automatic_rival'): status = 'ESPERA ROBOT'
    elif (s.get('voice') or {}).get('manual'): status = 'VOZ RESPALDO'
    elif not s.get('camera_connected'): status = 'SIN CAMARA'
    elif s.get('ready'): status = 'CONFIRMA'
    elif s.get('expected'): status = 'MUEVE RIVAL'
    elif s.get('candidate'): status = 'ESTABILIZANDO'
    elif s.get('mode') == 'engine' and not s.get('local_turn', s.get('turn') == 'white'): status = 'ESPERA MOTOR'
    elif check: status = 'EN JAQUE'
    elif 'contradic' in s.get('message','').lower() or 'distinta' in s.get('message','').lower() or 'sin confirmar' in s.get('message','').lower(): status = 'REVISA TABLERO'
    elif s.get('mode') in ('remote','lichess','azure') and not s.get('local_turn'): status = 'ESPERA RIVAL'
    else: status = 'JUEGA'
    mode = {'local':'LOCAL','engine':'STOCKFISH','remote':'MQTT','azure':'MQTT','lichess':'LICHESS'}.get(s.get('mode'),'LOCAL')
    link = ((s.get('azure_connected') if s.get('mode')=='azure' else s.get('remote_connected')) if mode=='MQTT' else s.get('lichess_connected') if mode=='LICHESS' else None)
    return '|'.join(['MC2',status,'BLANCAS' if s.get('turn')=='white' else 'NEGRAS',piece,move,kind,str(len(s.get('moves',[]))),str(int(s.get('page',0))%3),mode,'OK' if s.get('camera_connected') else 'NO','OK' if s.get('mqtt_connected') else 'NO','--' if link is None else 'OK' if link else 'NO','1' if check else '0'])+'\n'


@dataclass
class Feedback:
    previous: dict | None = None
    rejected_until: float = 0
    def clear(self):
        self.previous = None
        self.rejected_until = 0
    def update(self, s):
        old = self.previous
        self.previous = s
        if old is None: return None
        before, after = old.get('moves',[]), s.get('moves',[])
        # No replay after reset, restart, or change of match.
        if old.get('mode') != s.get('mode') or (old.get('match') or {}).get('game') != (s.get('match') or {}).get('game') or len(after)<len(before) or after[:len(before)]!=before or s.get('revision',0)<old.get('revision',0):
            self.rejected_until=0
            return None
        f = s.get('confirmation') or {}
        old_f = old.get('confirmation') or {}
        if f.get('count') is not None and f.get('count') != old_f.get('count') and f.get('ok') is False:
            self.rejected_until=time.monotonic()+2.5
            return 'reject'
        if len(after)>len(before):
            self.rejected_until=0
            _,_,_,check,mate=board_info(s)
            if mate: return 'mate'
            if s.get('outcome'): return 'finish'
            if check: return 'check'
            return 'ok'
        if s.get('outcome') and not old.get('outcome'):return 'finish'
        if s.get('fault') and s.get('fault')!=old.get('fault'): return 'reject'
        if s.get('expected') and s.get('expected')!=old.get('expected'): return 'rival'
        return None

def led_state(s):
    if s.get('fault') or (s.get('action_feedback') or {}).get('ok') is False:return 'error'
    if s.get('outcome'):return 'idle'
    if s.get('ready'):return 'ready'
    if s.get('sending') or s.get('expected') or not s.get('camera_connected'):return 'waiting'
    return 'idle'

