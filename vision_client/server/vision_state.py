"""One-move confirmation gate. No motor commands and no Hall impersonation."""
from time import monotonic

class Gate:
    def __init__(self, clock=monotonic):
        self.clock=clock
        self.clear()
    def clear(self):
        self.owner=None; self.seen=0; self.since=0; self.candidate=None
        self.message='Esperando camara'; self.last_sequence=-1; self.active=False; self.samples=0; self.frame=None
        self.clear_evidence()
    def clear_evidence(self):
        self.evidence=None; self.evidence_frame=None; self.evidence_since=0; self.evidence_seen=0; self.evidence_samples=0
    def observe(self, owner, sequence, candidate, message, active=True, frame=None, snapshot='', synchronized=False):
        now=self.clock()
        if self.owner not in (None,owner) and now-self.seen<5:
            raise ValueError('Ya hay otra camara conectada')
        if self.owner!=owner:
            self.clear(); self.owner=owner
        if sequence<=self.last_sequence:
            raise ValueError('Observacion antigua')
        self.last_sequence=sequence
        if not active: candidate=None
        if candidate!=self.candidate or now-self.seen>4 or not self.active:
            self.since=now; self.samples=0; self.frame=None
        if candidate is not None and (frame is None or frame!=self.frame):
            self.samples+=1; self.frame=frame
        self.active=active; self.candidate=candidate; self.seen=now; self.message=message
        # The stricter voice gate never treats missing/uncertain squares or reused
        # frames as proof. Legacy visual confirmation retains its original behavior.
        if not active or frame is None or len(snapshot)!=64 or any(c not in 'bknpqrBKNPQR.?' for c in snapshot):
            self.clear_evidence()
            return
        key=(candidate,snapshot,bool(synchronized and candidate is None))
        if self.evidence_frame is not None and frame<=self.evidence_frame:
            if key!=self.evidence: self.clear_evidence()
            return
        if key!=self.evidence or now-self.evidence_seen>2.5:
            self.evidence_since=now; self.evidence_samples=0
        self.evidence=key; self.evidence_frame=frame
        self.evidence_seen=now; self.evidence_samples+=1
    def current_snapshot(self):
        if self.fresh() and self.active and self.evidence is not None and self.clock()-self.evidence_seen<=2.5:
            return self.evidence[1]
        return ''
    def _stable_evidence(self,key):
        return bool(self.current_snapshot() and self.evidence==key and self.evidence_samples>=2
                    and self.evidence_seen-self.evidence_since>=2)
    def synchronized(self,snapshot):
        return '?' not in snapshot and self.candidate is None and self._stable_evidence((None,snapshot,True))
    def physical_ready(self,candidate,snapshot):
        return '?' not in snapshot and self.ready() and self._stable_evidence((candidate,snapshot,False))
    def diagnostics(self,official):
        raw=self.current_snapshot()
        def square(i):return chr(97+i%8)+str(i//8+1)
        unknown=[square(i) for i,a in enumerate(raw) if a=='?']
        mismatch=[square(i) for i,(a,b) in enumerate(zip(raw,official)) if a!='?' and a!=b]
        stable=self.synchronized(official)
        evidence_seconds=round(max(0,self.evidence_seen-self.evidence_since),1) if raw else 0
        if not self.fresh() or not self.active:reason='Camara pausada o sin imagen reciente'
        elif not raw:reason='Esperando lectura valida de las 64 casillas'
        elif self.candidate:reason='Jugada visual pendiente: '+self.candidate
        elif mismatch:reason='Posicion distinta: '+', '.join(mismatch[:8])
        elif unknown:reason='Casillas inciertas ('+str(len(unknown))+'): '+', '.join(unknown[:8])
        elif not stable:reason=f'Estabilizando posicion ({min(2,evidence_seconds):.1f}/2 s)'
        else:reason='Posicion sincronizada'
        return dict(synchronized=stable,unknown=unknown,mismatch=mismatch,reliable=len(raw)-len(unknown),
                    samples=self.evidence_samples if raw else 0,seconds=evidence_seconds,reason=reason)
    def fresh(self):
        return self.owner is not None and self.clock()-self.seen<=4
    def ready(self):
        return self.fresh() and self.active and self.candidate is not None and self.samples>=2 and self.clock()-self.since>=2
    def consume(self):
        if not self.ready(): raise ValueError('No hay jugada visual estable; espera y vuelve a confirmar')
        candidate=self.candidate; self.candidate=None; self.since=self.clock(); self.samples=0; self.frame=None
        self.clear_evidence(); self.message='Jugada confirmada; esperando nueva imagen'
        return candidate


def conflicting_squares(snapshot, expected):
    """Both strings in a1..h8 order; '?' is uncertain, not an empty square."""
    if not snapshot: return []
    if len(snapshot)!=64 or len(expected)!=64 or any(c not in 'bknpqrBKNPQR.?' for c in snapshot):
        raise ValueError('Lectura de casillas no valida')
    return [chr(97+i%8)+str(i//8+1) for i,(a,b) in enumerate(zip(snapshot,expected)) if a!='?' and a!=b]

def exact_successor(board,snapshot,piece_snapshot,expected_required=False,expected=None):
    """Independent of speculative PGN. Only a complete, unambiguous exact legal position.
    Promotions are resolved separately by the existing explicit chooser."""
    if len(snapshot)!=64 or any(c not in 'bknpqrBKNPQR.' for c in snapshot):
        return None
    if snapshot==piece_snapshot(board):return ''
    if board.is_game_over():return None
    matches=[]
    for move in board.legal_moves:
        if expected_required and move.uci()!=expected:continue
        pos=board.copy(stack=False);pos.push(move)
        if piece_snapshot(pos)==snapshot:matches.append(move.uci())
    return matches[0] if len(matches)==1 else None
