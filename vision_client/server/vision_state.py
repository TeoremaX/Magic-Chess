"""One-move confirmation gate. No motor commands and no Hall impersonation."""
from time import monotonic

class Gate:
    def __init__(self, clock=monotonic):
        self.clock=clock
        self.clear()
    def clear(self):
        self.owner=None; self.seen=0; self.since=0; self.candidate=None
        self.message='Esperando camara'; self.last_sequence=-1; self.active=False; self.samples=0; self.frame=None
    def observe(self, owner, sequence, candidate, message, active=True, frame=None):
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
    def fresh(self):
        return self.owner is not None and self.clock()-self.seen<=4
    def ready(self):
        return self.fresh() and self.active and self.candidate is not None and self.samples>=2 and self.clock()-self.since>=2
    def consume(self):
        if not self.ready(): raise ValueError('No hay jugada visual estable; espera y vuelve a confirmar')
        candidate=self.candidate; self.candidate=None; self.since=self.clock(); self.samples=0; self.frame=None
        self.message='Jugada confirmada; esperando nueva imagen'
        return candidate


def conflicting_squares(snapshot, expected):
    """Both strings in a1..h8 order; '?' is uncertain, not an empty square."""
    if not snapshot: return []
    if len(snapshot)!=64 or len(expected)!=64 or any(c not in 'bknpqrBKNPQR.?' for c in snapshot):
        raise ValueError('Lectura de casillas no valida')
    return [chr(97+i%8)+str(i//8+1) for i,(a,b) in enumerate(zip(snapshot,expected)) if a!='?' and a!=b]
