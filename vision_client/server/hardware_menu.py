"""Optional local hardware menu. No new BLE protocol for the encoder.
Only the official core reset endpoint may create a game."""
from dataclasses import dataclass
import os,re
from game_controls import LABELS
ITEMS=('VOLVER','DOS JUGADORES','STOCKFISH B','AZURE PERSONA','AZURE BOT','LICHESS','STOCKFISH N')
DETAILS=('Continua la partida','Partida local','Tu juegas con blancas','Emparejamiento online','Bot en el servidor','Board API personal','Tu juegas con negras')
MODES=(None,'local','engine','azure','azure_bot','lichess','engine_black')

def signature(s):
    m=s.get('match') or {}
    return (s.get('revision'),s.get('mode'),m.get('game'))

def block_reason(s):
    if (s.get('robot') or {}).get('pending'):return 'Impresora pendiente'
    if s.get('sending') or s.get('switching'): return 'Envio pendiente'
    # Never leave a running online match from a small physical menu.
    if s.get('mode') in ('remote','lichess','azure') and not s.get('outcome'):
        return 'Partida online activa'
    return ''

def profile(mode,env=None):
    env=os.environ if env is None else env
    d={'mode':mode,'confirmed':True,'game':'','peer':'','color':'white'}
    if mode=='engine_black':
        d.update(mode='engine',color='black')
    elif mode in ('azure','azure_bot'):
        d.update(mode='azure',kind='bot' if mode=='azure_bot' else 'human',player_name=env.get('VISION_PLAYER_NAME','Teo'),bot_level='sf_1600',color='random',time_control_sec=600)
        if not env.get('VISION_REMOTE_PASSWORD'):raise ValueError('Configura Azure en PC')
    elif mode=='remote':
        d.update(game=env.get('VISION_MENU_REMOTE_GAME',''),peer=env.get('VISION_MENU_REMOTE_PEER',''),color=env.get('VISION_MENU_REMOTE_COLOR','white'))
        if not env.get('VISION_REMOTE_HOST'):raise ValueError('Configura broker')
    elif mode=='lichess':
        d.update(game=env.get('VISION_MENU_LICHESS_GAME',''),color=env.get('VISION_MENU_LICHESS_COLOR','white'))
        if not env.get('VISION_LICHESS_USER') or not env.get('VISION_LICHESS_TOKEN'):raise ValueError('Configura Lichess')
    if mode in ('remote','lichess'):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',d['game']):raise ValueError('Falta ID de partida')
        if d['color'] not in ('white','black'):raise ValueError('Color invalido')
        if mode=='remote' and (not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',d['peer']) or d['peer']==env.get('VISION_BOARD_ID','board_01')):raise ValueError('Falta rival valido')
    return d

@dataclass
class Menu:
    phase:str='closed'
    idx:int=0
    yes:bool=False
    origin:tuple|None=None
    error:str=''
    target:dict|None=None
    actions:tuple=()
    def items(self):return ITEMS+tuple(LABELS[a] for a in self.actions)
    def details(self):return DETAILS+tuple('Accion sobre partida' for _ in self.actions)
    def open(self,s):
        self.phase='browse';self.idx=0;self.yes=False;self.origin=signature(s);self.error='';self.target=None;self.actions=tuple(s.get('game_actions',()))
    def close(self):
        self.phase='closed';self.idx=0;self.origin=None;self.yes=False;self.error='';self.target=None;self.actions=()
    def fail(self,msg):
        self.phase='error';self.error=ascii_line(msg,27)
    def event(self,typ,delta,s,env=None):
        """Return ('confirm'/'page'/'reset'/'handled', data).
        Caller holds core lock. No network or IO here."""
        if self.phase=='busy':return 'handled',None
        if self.phase!='closed' and signature(s)!=self.origin:
            self.close()
            return 'page',0  # Consume this event; never reinterpret as a game confirmation.
        if self.phase=='closed':
            if typ=='confirm':return 'confirm',None
            if typ=='rotate':
                n=(int(s.get('page',0))+delta)%4
                if n==3:self.open(s);return 'handled',None
                return 'page',n
            return 'handled',None
        if self.phase=='error':
            if typ=='confirm':self.phase='browse'
            return 'handled',None
        if self.phase=='browse':
            if typ=='rotate':self.idx=(self.idx+delta)%len(self.items())
            elif typ=='confirm':
                if self.idx==0:self.close();return 'page',0
                if self.idx>=len(ITEMS):
                    a=self.actions[self.idx-len(ITEMS)]
                    if a not in s.get('game_actions',[]):self.fail('Accion no disponible')
                    else:self.target={'action':a};self.phase='confirm';self.yes=False
                    return 'handled',None
                why=block_reason(s)
                if why:self.fail(why)
                else:
                    try:self.target=profile(MODES[self.idx],env);self.phase='confirm';self.yes=False
                    except ValueError as e:self.fail(str(e))
            return 'handled',None
        if self.phase=='confirm':
            if typ=='rotate':self.yes=not self.yes
            elif typ=='confirm':
                if not self.yes:self.phase='browse'
                else:
                    if self.target and 'action' in self.target:
                        a=self.target['action']
                        if a not in s.get('game_actions',[]):self.fail('Accion no disponible')
                        else:
                            self.phase='busy'
                            return 'game_action',(a,self.origin)
                        return 'handled',None
                    why=block_reason(s)
                    if why:self.fail(why)
                    else:
                        self.phase='busy'
                        return 'reset',(dict(self.target),self.origin)
            return 'handled',None
        return 'handled',None
    def view(self):
        if self.phase=='closed':return None
        if self.phase=='browse':
            items=self.items();n=len(items)
            return dict(title='MENU DE PARTIDA',pos=f'{self.idx+1}/{n}',prev=items[(self.idx-1)%n],selected=items[self.idx],next=items[(self.idx+1)%n],detail=self.details()[self.idx],hint='GIRA Y PULSA',accent='B')
        if self.phase=='confirm':
            m=self.target or {}
            if 'action' in m:
                return dict(title='ACCION PARTIDA',pos=LABELS[m['action']],prev='',selected='EJECUTAR' if self.yes else 'CANCELAR',next='Cancelar' if self.yes else 'Ejecutar',detail='Requiere confirmacion',hint='Pulsa para confirmar',accent='G' if self.yes else 'Y')
            detail=('Blancas' if m.get('color')=='white' else 'Negras')+' '+m.get('game','') if m.get('mode') in ('remote','lichess') else 'Coloca las 32 piezas'
            return dict(title='NUEVA PARTIDA',pos=ITEMS[self.idx],prev='',selected='INICIAR' if self.yes else 'CANCELAR',next='Cancelar' if self.yes else 'Iniciar',detail=detail,hint='Pulsa para confirmar',accent='G' if self.yes else 'Y')
        if self.phase=='busy':
            return dict(title='NUEVA PARTIDA',pos='',prev='',selected='CARGANDO',next='',detail='Espera un momento',hint='No muevas piezas',accent='B')
        return dict(title='NO DISPONIBLE',pos='',prev='',selected='VOLVER',next='',detail=self.error,hint='Pulsa para volver',accent='R')

def ascii_line(s,n):
    import unicodedata
    return unicodedata.normalize('NFKD',str(s)).encode('ascii','ignore').decode().replace('|',' ').replace('\r',' ').replace('\n',' ')[:n]

def menu_frame(m):
    if not m:return None
    limits={'title':19,'pos':20,'prev':20,'selected':14,'next':20,'detail':27,'hint':27,'accent':1}
    return 'MC3|'+ '|'.join(ascii_line(m.get(k,''),n) for k,n in limits.items())+'\n'

