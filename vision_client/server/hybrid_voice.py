"""One authoritative referee: voice proposes, vision or explicit voice consent proves, confirmation commits.
All controller methods run under core.lock. No IO, board mutation or motor commands."""
import os
import time
from pathlib import Path
import sys
# The protocol and vocabulary are shared with the existing standalone console.
root=str(Path(__file__).resolve().parents[1])
if root not in sys.path:sys.path.insert(0,root)
from edge_voice.dataset_store import FILES, RANKS

MODES=('auto','vision','assisted','fallback')
PROMOTION={'q':'Dama','r':'Torre','b':'Alfil','n':'Caballo'}
PROMPTS=('Columna origen','Fila origen','Columna destino','Fila destino')


class HybridVoice:
    def __init__(self,core,clock=time.monotonic,mode=None):
        self.core=core;self.clock=clock
        self.mode=mode or os.getenv('VISION_INPUT_MODE','auto')
        if self.mode not in MODES:self.mode='auto'
        self.connected=False;self.link_message='Buscando MCVoice';self.guided=False;self.capture_until=0;self.window_seconds=1.5
        self.session=0;self.request=0;self.phase='idle';self.note=''
        self.partial='';self.choices=[];self.index=0;self.last=None
        self.owner=None;self.origin=None;self.deadline=0;self.not_before=0;self.retries=0
        self.manual_ack=False;self.origin_expected=None
    @property
    def manual(self):return self.mode=='fallback'
    @property
    def active(self):return self.phase!='idle'
    @property
    def proposed(self):return self.choices[self.index] if self.choices else None
    def signature(self):
        c=self.core
        return (c.revision,c.mode,(c.match or {}).get('game'),c.board.fen())
    def cancel(self,note='Dictado cancelado'):
        self.session+=1;self.phase='idle';self.partial='';self.choices=[];self.index=0;self.origin=None;self.note=note;self.manual_ack=False;self.origin_expected=None
    def set_link(self,ready,message,guided=False,seconds=3.0):
        self.connected=bool(ready);self.link_message=message;self.guided=bool(ready and guided)
        self.window_seconds=seconds if self.guided else 1.5
        if not ready and self.active and self.phase!='physical':self.cancel('Microfono desconectado; repite o juega a mano')
    def set_mode(self,mode):
        if mode not in MODES:raise ValueError('Modo de entrada no valido')
        if self.mode!=mode:
            if getattr(self.core,'robot_pending',None):raise ValueError('Espera verificacion o recuperacion de la impresora')
            if self.manual and not self.synchronized():
                raise ValueError('Antes de volver a vision, recoloca el tablero y espera sincronizacion completa')
            self.cancel('Modo de entrada cambiado');self.mode=mode
    def automatic_rival(self):
        return bool(getattr(self.core,'robot_handles_rival',lambda:False)())
    def eligible(self):
        c=self.core
        if not c.can_confirm() or self.automatic_rival():return False
        if self.manual and c.expected_required():
            # Only acknowledge the exact move already received from the rival/motor.
            return bool(c.expected and any(m.uci()==c.expected for m in c.board.legal_moves))
        return not c.expected_required() and not c.expected and (c.mode!='lichess' or getattr(c,'lichess_status','')=='started')
    def synchronized(self):
        return self.core.gate.synchronized(self.core.piece_snapshot(self.core.board))
    def capture_allowed(self):
        return self.manual or self.synchronized()
    def prompt(self):
        return 'Di CONFIRMAR o CANCELAR' if self.manual_ack else PROMPTS[len(self.partial)]
    def start_reason(self):
        c=self.core
        if self.mode=='vision':return 'Modo solo vision'
        if self.active:return 'Ya hay una sesion de voz'
        if self.automatic_rival():return 'La impresora ejecuta la jugada rival; no necesitas confirmar'
        if not self.eligible():return 'Espera tu turno o la conexion'
        if not self.connected:return self.link_message
        if self.manual:return ''
        if c.promotion or c.gate.candidate:return 'Confirma o estabiliza primero la jugada visual'
        if not self.synchronized():return c.gate.diagnostics(c.piece_snapshot(c.board))['reason']
        return ''
    def start(self):
        why=self.start_reason()
        if why:raise ValueError(why)
        self.session+=1;self.origin=self.signature();self.owner=self.core.gate.owner;self.origin_expected=self.core.expected
        self.partial='';self.choices=[];self.index=0;self.last=None;self.retries=0
        self.manual_ack=False
        self.deadline=self.clock()+100
        if self.manual and self.core.expected_required():
            self.partial=self.core.expected[:4];self.choices=[self.core.expected]
            self.prepare_manual('Reproduce la jugada recibida y comprueba su posicion')
        else:self.prepare('Dictado sin verificacion visual' if self.manual else 'No muevas piezas durante el dictado')
    def prepare(self,note):
        self.phase='prepare';self.note=note;self.not_before=self.clock()+2.5
    def prepare_manual(self,note):
        self.manual_ack=True;self.retries=0
        self.deadline=self.clock()+100
        self.prepare(note)
        self.not_before=self.clock()+4
    def refresh(self):
        if not self.active:return
        c=self.core
        if self.signature()!=self.origin or (self.manual and c.expected!=self.origin_expected):
            self.cancel('Sesion cerrada: cambio de partida o turno');return
        if self.phase=='physical':
            # A lost camera or a different move BLOCKS confirmation. Never
            # reinterpret a press as an ordinary visual confirmation.
            return
        if not self.eligible():
            self.cancel('Dictado cancelado: partida o turno no disponible');return
        if self.clock()>=self.deadline:
            self.cancel('Tiempo agotado; revisa el tablero');return
        if self.manual:return
        if not c.gate.fresh() or not c.gate.active or c.gate.owner!=self.owner:
            self.cancel('Camara no disponible; dictado cancelado');return
        raw=c.gate.current_snapshot()
        official=c.piece_snapshot(c.board)
        if raw and c.gate.evidence_samples>=2 and c.gate.evidence_seen-c.gate.evidence_since>=1 and any(a!='?' and a!=b for a,b in zip(raw,official)):
            self.cancel('Tablero ha cambiado; repite la jugada o confirma visualmente');return
    def claim(self):
        self.refresh()
        if self.phase!='prepare' or self.clock()<self.not_before or not self.connected or not self.capture_allowed():return None
        self.phase='arming';self.note='Iniciando microfono; espera la senal';self.request+=1
        return (self.session,self.request)
    def ticket_live(self,ticket):
        self.refresh()
        return self.phase in ('arming','listening','processing') and ticket==(self.session,self.request)
    def capture_started(self,ticket,seconds,received_at=None):
        if self.ticket_live(ticket) and self.phase=='arming':
            self.phase='listening';self.window_seconds=seconds
            self.capture_until=(self.clock() if received_at is None else min(received_at,self.clock()))+seconds
            self.note='Habla ahora (una palabra)';self.capture_phase()
    def capture_phase(self):
        if self.phase=='listening' and self.clock()>=self.capture_until:
            self.phase='processing';self.note='Analizando palabra en el Sense'
    def retry(self,note):
        self.retries+=1
        if self.retries>=5:self.cancel('Demasiados intentos; vuelve a pulsar o juega a mano')
        else:self.prepare(note)
    def result(self,ticket,event):
        if not self.ticket_live(ticket):return
        if self.phase=='arming':
            self.retry('No llego confirmacion de inicio; repite');return
        if not self.capture_allowed():
            self.prepare('Lectura visual incierta; retira la mano');return
        if event.get('kind')!=2:
            self.retry('Error de audio; repite');return
        label=event.get('label');confidence=event.get('confidence',0)
        self.last={'label':label,'confidence':confidence,'rms':event.get('rms'),'peak':event.get('peak')}
        if confidence<.8 or label in ('ruido','desconocido'):
            self.retry('No reconocido; repite mas cerca');return
        if label=='cancelar':
            self.cancel();return
        if self.manual_ack:
            if label!='confirmar':
                self.retry('Repite CONFIRMAR o CANCELAR');return
            # A distinct capture after the complete proposal. No generic encoder
            # or web confirmation can produce this state.
            self.phase='manual_approved';self.note='Confirmacion de voz recibida'
            return True
        vocabulary=FILES if len(self.partial)%2==0 else RANKS
        if label not in vocabulary:
            self.retry('Palabra inesperada; repite');return
        char=('abcdefgh' if len(self.partial)%2==0 else '12345678')[vocabulary.index(label)]
        prefix=self.partial+char
        legal=[m.uci() for m in self.core.board.legal_moves if m.uci().startswith(prefix)]
        if not legal:
            self.retry('Coordenada sin jugada legal; repite');return
        self.partial=prefix;self.retries=0
        if len(prefix)<4:self.prepare('Reconocida: '+label);return
        self.choices=sorted(legal,key=lambda u:'qrbn'.find(u[-1]) if len(u)==5 else 0)
        self.index=0;self.phase='proposal';self.note='Comprueba la jugada; pulsa para autorizar'
        if self.manual:
            if len(self.choices)>1:self.note='Elige la pieza y autoriza antes de decir CONFIRMAR'
            else:self.prepare_manual('Comprueba '+self.proposed+'; di CONFIRMAR si es correcta')
    def rewind(self):
        self.refresh()
        if self.phase not in ('prepare','arming','listening','processing','proposal') or not self.partial:
            raise ValueError('No hay coordenada que corregir')
        # Invalidate the in-flight capture even if the BLE response arrives later.
        if self.manual and self.core.expected_required():raise ValueError('La jugada recibida no se puede cambiar')
        self.manual_ack=False
        self.request+=1;self.partial=self.partial[:-1];self.choices=[];self.index=0;self.retries=0
        self.deadline=self.clock()+60;self.prepare('Repite la ultima coordenada')
    def authorize(self):
        self.refresh()
        if self.phase!='proposal':raise ValueError('No hay propuesta de voz')
        if self.manual:
            self.prepare_manual('Comprueba '+self.proposed+'; di CONFIRMAR si es correcta');return
        if not self.synchronized():raise ValueError('Espera tablero sincronizado antes de autorizar')
        if getattr(self.core,'robot_voice_local_enabled',lambda:False)():
            self.core.schedule_local_voice_move(self.proposed)
            return
        self.phase='physical';self.deadline=self.clock()+120;self.note='Mueve la pieza fisicamente; luego confirma'
    def choose(self,piece):
        self.refresh()
        if self.phase!='proposal' or len(self.choices)<2:raise ValueError('No hay coronacion de voz')
        opts=[u[-1] for u in self.choices]
        if piece not in opts:raise ValueError('Pieza no valida')
        self.index=opts.index(piece)
    def promotion_piece(self,base):
        if self.phase=='physical' and self.signature()==self.origin and self.proposed and len(self.proposed)==5 and self.proposed[:4]==base:
            return self.proposed[-1]
    def physical_ready(self):
        if self.phase!='physical' or self.signature()!=self.origin or not self.eligible() or self.clock()>=self.deadline:return False
        c=self.core
        if c.gate.owner!=self.owner:return False
        target=next((m for m in c.board.legal_moves if m.uci()==self.proposed),None)
        if target is None:return False
        copy=c.board.copy();copy.push(target)
        return c.gate.physical_ready(self.proposed,c.piece_snapshot(copy))
    def manual_ready_move(self):
        self.refresh()
        if not self.manual or self.phase!='manual_approved' or not self.manual_ack or not self.eligible():
            raise ValueError('Se requiere confirmacion de voz independiente')
        if self.proposed not in [m.uci() for m in self.core.board.legal_moves]:
            raise ValueError('Jugada de voz ilegal o caducada')
        if self.core.expected_required() and self.proposed!=self.core.expected:
            raise ValueError('No coincide con la jugada recibida')
        return self.proposed
    def complete(self):
        if self.phase=='manual_approved':self.cancel('Jugada confirmada por voz; sin verificacion visual')
        elif self.phase=='physical':self.cancel('Jugada de voz verificada y confirmada')
    def guard_confirmation(self):
        # Do not let an expired/cancelled active session fall through on this same request.
        was_active=self.active
        self.refresh()
        if self.manual:raise ValueError('Respaldo por voz: di CONFIRMAR tras comprobar la propuesta')
        if was_active and not self.active:raise ValueError(self.note)
        if self.active and not self.physical_ready():
            raise ValueError('Confirma solo la jugada fisica exacta autorizada por voz')
    def encoder(self,typ,delta):
        """Return True only for a valid final physical confirmation."""
        if typ=='rotate':
            if self.phase=='proposal' and len(self.choices)>1:self.index=(self.index+delta)%len(self.choices)
            else:self.cancel()
        elif self.phase=='proposal':
            try:self.authorize()
            except ValueError as exc:self.note=str(exc)
        elif self.phase=='physical':
            return self.physical_ready()
        # Press during prepare/listening never starts another request.
        return False
    def view(self,update_phase=True):
        if not self.active:return None
        if self.phase in ('prepare','arming','listening','processing'):
            if update_phase:self.capture_phase()
            waiting=self.phase=='prepare' and not self.capture_allowed()
            return dict(title='VOZ SIN CAMARA' if self.manual else 'VOZ / DICTADO',pos=self.proposed if self.manual_ack else f'{len(self.partial)+1}/4  {self.partial}',prev='',next='Gira: cancelar',selected='ESPERA' if waiting else 'HABLA AHORA' if self.phase=='listening' else 'PROCESANDO' if self.phase=='processing' else 'PREPARATE',detail=self.prompt(),hint='Comprueba jugada' if self.manual_ack else 'Retira la mano' if waiting else 'Una palabra cada vez',accent='G' if self.phase=='listening' else 'Y' if self.phase=='processing' else 'B')
        if self.phase=='proposal':
            selected=PROMOTION[self.proposed[-1]].upper() if len(self.choices)>1 else self.proposed.upper()
            return dict(title='PROPUESTA DE VOZ',pos=self.proposed,prev='',next='Gira: elegir' if len(self.choices)>1 else 'Gira: cancelar',selected=selected,detail='Elige pieza correcta' if self.manual else 'No muevas aun la pieza',hint='PULSA PARA AUTORIZAR',accent='Y')
        if self.phase=='manual_approved':return dict(title='VOZ SIN CAMARA',pos=self.proposed,prev='',next='',selected='CONFIRMADA',detail='Procesando jugada',hint='Sin verificacion visual',accent='Y')
        ready=self.physical_ready()
        wrong=self.core.gate.candidate not in (None,self.proposed)
        expired=self.clock()>=self.deadline
        return dict(title='VALIDACION FISICA',pos=self.proposed,prev='',next='Gira: cancelar',selected='CONFIRMA' if ready else 'CANCELA' if expired else 'RECOLOCA' if wrong else 'MUEVE PIEZA',detail=self.proposed+' '+(PROMOTION.get(self.proposed[-1],'') if len(self.proposed)==5 else ''),hint='PULSA PARA CONFIRMAR' if ready else 'GIRA PARA CANCELAR' if expired else 'Espera lectura exacta',accent='G' if ready else 'R' if wrong else 'Y')
    def status(self):
        self.capture_phase();ready=self.physical_ready()
        note=self.note
        if self.phase=='physical':
            if ready:note='Jugada fisica exacta; pulsa para confirmar'
            elif self.clock()>=self.deadline:note='Tiempo agotado: recoloca y cancela el dictado'
            elif self.core.gate.owner!=self.owner or not self.core.gate.fresh():note='Camara perdida; cancela o recupera la lectura'
            elif self.core.gate.candidate not in (None,self.proposed):note='Jugada distinta: recoloca o cancela'
            else:note='Reproduce '+self.proposed+' y espera lectura completa'
        reason=self.start_reason()
        return dict(mode=self.mode,phase=self.phase,connected=self.connected,link=self.link_message,can_start=not reason,start_reason=reason,
                    guided=self.guided,window_seconds=self.window_seconds,capture_seconds=round(max(0,self.capture_until-self.clock()),1) if self.phase=='listening' else 0,
                    manual=self.manual,manual_ack=self.manual_ack,expected_ack=bool(self.manual and self.active and self.origin_expected),
                    prompt=self.prompt() if self.phase in ('prepare','arming','listening','processing') else '',partial=self.partial,proposal=self.proposed,
                    promotions=[u[-1] for u in self.choices] if len(self.choices)>1 else [],message=note,ready=ready,last=self.last,session=self.session)
