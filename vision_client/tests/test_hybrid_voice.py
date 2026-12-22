"""Deterministic policy tests; no radio, tokens, camera or dependencies."""
import sys,unittest,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'server'))
from hybrid_voice import HybridVoice
from vision_state import Gate
from edge_voice.voice_ble_protocol import decode,PACKET

START='RNBQKBNR'+'P'*8+'.'*32+'p'*8+'rnbqkbnr'
def after(uci,s=START):
    squares=list(s)
    a,b=(ord(uci[i])-97+8*(int(uci[i+1])-1) for i in (0,2))
    squares[b]=squares[a] if len(uci)==4 else uci[-1].upper()
    squares[a]='.'
    return ''.join(squares)

class Move:
    def __init__(self,u):self.u=u
    def uci(self):return self.u
class Board:
    def __init__(self,s=START,legal=('e2e4','e2e3','d2d4')):
        self.s=s;self.legal_moves=[Move(u) for u in legal]
    def fen(self):return self.s
    def copy(self):return Board(self.s,[m.uci() for m in self.legal_moves])
    def push(self,m):self.s=after(m.uci(),self.s)
class Core:
    def __init__(self,clock):
        self.board=Board();self.gate=Gate(clock);self.revision=0;self.mode='local';self.match={};self.expected=None
        self.promotion=None;self.allow=True;self.rival=False;self.lock=threading.RLock()
    def piece_snapshot(self,b):return b.s
    def expected_required(self):return self.rival
    def can_confirm(self):return self.allow

class TestHybrid(unittest.TestCase):
    def setUp(self):
        self.t=100;self.seq=0;self.c=Core(lambda:self.t);self.v=HybridVoice(self.c,lambda:self.t,'auto')
        self.v.set_link(True,'OK')
    def frame(self,raw=None,candidate=None,sync=True,delta=0,frame=None,active=True):
        self.t+=delta;self.seq+=1
        self.c.gate.observe('camera123',self.seq,candidate,'test',active=active,frame=frame if frame is not None else self.seq,
                            snapshot=self.c.board.s if raw is None else raw,synchronized=sync)
    def stable(self,raw=None,candidate=None,sync=True):
        self.frame(raw,candidate,sync);self.frame(raw,candidate,sync,2)
    def begin(self):
        self.stable();self.v.start()
    def word(self,label,confidence=.99):
        for _ in range(3):self.frame(delta=1)
        ticket=self.v.claim();self.assertIsNotNone(ticket)
        self.assertEqual(self.v.phase,'arming');self.v.capture_started(ticket,3);self.assertEqual(self.v.phase,'listening')
        self.frame(delta=1)
        self.v.result(ticket,dict(kind=2,label=label,confidence=confidence,rms=800,peak=4000))
        return ticket
    def propose(self):
        self.begin()
        for w in ('eco','dos','eco','cuatro'):self.word(w)
        self.assertEqual(self.v.proposed,'e2e4')
        self.assertEqual(self.v.phase,'proposal')
    def test_strict_requires_complete_distinct_frames(self):
        self.stable('?'*64);self.assertFalse(self.v.synchronized())
        self.frame(frame=500);self.frame(delta=2,frame=500)
        self.assertFalse(self.v.synchronized())
        self.frame(frame=501);self.assertTrue(self.v.synchronized())
        self.frame(delta=3,frame=501);self.assertFalse(self.v.synchronized())
    def test_no_voice_if_pending_vision(self):
        self.stable(after('e2e4'),'e2e4',False)
        self.assertTrue(self.c.gate.ready())
        self.assertRaises(ValueError,self.v.start)
    def test_require_link_turn_and_mode(self):
        self.stable()
        self.c.rival=True;self.assertRaises(ValueError,self.v.start)
        self.c.rival=False;self.c.allow=False;self.assertRaises(ValueError,self.v.start)
        self.c.allow=True;self.v.set_link(False,'OFF');self.assertRaises(ValueError,self.v.start)
        self.v.set_link(True,'OK');self.v.set_mode('vision');self.assertRaises(ValueError,self.v.start)
    def test_words_propose_only_authorize_then_exact_physical(self):
        self.propose()
        self.assertEqual(self.c.board.s,START)
        self.assertRaises(ValueError,self.v.guard_confirmation)
        self.assertFalse(self.v.encoder('confirm',0))
        self.assertEqual(self.v.phase,'physical')
        self.assertRaises(ValueError,self.v.guard_confirmation)
        self.stable(after('d2d4'),'d2d4',False)
        self.assertTrue(self.c.gate.ready())
        self.assertRaises(ValueError,self.v.guard_confirmation)
        self.assertFalse(self.v.encoder('confirm',0))
        self.stable(after('e2e4'),'e2e4',False)
        self.assertTrue(self.v.physical_ready())
        self.assertTrue(self.v.encoder('confirm',0))
        self.v.guard_confirmation()
        self.assertEqual(self.c.board.s,START) # controller never commits
        self.c.board.push(Move('e2e4'));self.c.revision+=1;self.c.gate.clear_evidence();self.v.complete()
        self.assertFalse(self.v.active)
    def test_partial_snapshot_cannot_confirm(self):
        self.propose();self.v.authorize()
        s=after('e2e4');self.stable('?'+s[1:],'e2e4',False)
        self.assertTrue(self.c.gate.ready());self.assertFalse(self.v.physical_ready())
    def test_illegal_low_confidence_and_late_results(self):
        self.begin()
        self.word('alfa');self.assertEqual(self.v.partial,'')
        self.word('eco',.5);self.assertEqual(self.v.partial,'')
        ticket=self.word('eco');self.assertEqual(self.v.partial,'e')
        self.v.cancel();self.stable();self.v.start()
        self.v.result(ticket,dict(kind=2,label='dos',confidence=1))
        self.assertEqual(self.v.partial,'')
    def test_change_during_dictation_cancels(self):
        self.begin();self.frame(after('e2e4'),'e2e4',False);self.v.refresh()
        self.assertTrue(self.v.active) # one frame is not enough to abort
        self.frame(after('e2e4'),'e2e4',False,delta=1.1);self.v.refresh()
        self.assertFalse(self.v.active)
    def test_turn_change_and_radio_disconnect(self):
        self.begin();self.v.set_link(False,'OFF');self.assertFalse(self.v.active)
        self.v.set_link(True,'OK');self.stable();self.v.start();self.c.revision+=1;self.v.refresh()
        self.assertFalse(self.v.active)
    def test_physical_timeout_and_disconnect_fail_closed(self):
        self.propose();self.v.authorize();self.v.set_link(False,'OFF')
        self.c.allow=False;self.v.refresh();self.assertTrue(self.v.active)
        self.c.allow=True;self.t+=121;self.stable(after('e2e4'),'e2e4',False)
        self.v.refresh();self.assertTrue(self.v.active)
        self.assertRaises(ValueError,self.v.guard_confirmation)
        self.v.encoder('rotate',1);self.assertFalse(self.v.active)
    def test_promotion_choice(self):
        initial='....K...' + '.'*40+'P.......'+'....k...'
        self.c.board=Board(initial,tuple('a7a8'+p for p in 'qrbn'))
        self.begin()
        for w in ('alfa','siete','alfa','ocho'):self.word(w)
        self.assertEqual(self.v.proposed,'a7a8q')
        self.v.encoder('rotate',1);self.assertEqual(self.v.proposed,'a7a8r')
        self.v.authorize();self.assertEqual(self.v.promotion_piece('a7a8'),'r')
        self.stable(after('a7a8q',initial),'a7a8q',False)
        self.assertFalse(self.v.physical_ready())
        self.stable(after('a7a8r',initial),'a7a8r',False)
        self.assertTrue(self.v.physical_ready())
    def test_no_prompt_until_start_ack(self):
        self.begin()
        for _ in range(3):self.frame(delta=1)
        ticket=self.v.claim()
        self.assertEqual(self.v.view()['selected'],'PREPARATE')
        stale=(ticket[0],ticket[1]+1)
        self.v.capture_started(stale,3);self.assertEqual(self.v.phase,'arming')
        self.v.capture_started(ticket,3);self.assertEqual(self.v.view()['selected'],'HABLA AHORA')
        for _ in range(3):self.frame(delta=1)
        self.assertEqual(self.v.view()['selected'],'PROCESANDO')
        self.v.result(ticket,dict(kind=2,label='eco',confidence=.99))
        self.assertEqual(self.v.partial,'e')
    def test_uncertain_squares_reason(self):
        self.stable('?' + START[1:])
        self.assertIn('a1',self.v.start_reason());self.assertFalse(self.v.status()['can_start'])
    def test_rewind_last_word_without_committing(self):
        self.propose();self.v.rewind();self.assertEqual(self.v.partial,'e2e')
        self.assertEqual(self.v.phase,'prepare');self.word('tres')
        self.assertEqual(self.v.proposed,'e2e3');self.assertEqual(self.c.board.s,START)
    def manual_word(self,label,confidence=.99,process=None):
        self.t+=5
        ticket=self.v.claim();self.assertIsNotNone(ticket)
        self.v.capture_started(ticket,3)
        self.t+=3
        event=dict(kind=2,label=label,confidence=confidence)
        output=process(ticket,event) if process else self.v.result(ticket,event)
        return ticket,output
    def manual_propose(self):
        self.v.set_mode('fallback');self.v.start()
        for w in ('eco','dos','eco','cuatro'):self.manual_word(w)
        self.assertEqual(self.v.proposed,'e2e4')
        self.assertTrue(self.v.manual_ack)
    def test_fallback_requires_distinct_spoken_confirmation(self):
        self.manual_propose()
        self.assertEqual(self.c.board.s,START)
        self.assertFalse(self.v.encoder('confirm',0))
        self.assertRaises(ValueError,self.v.guard_confirmation)
        self.assertRaises(ValueError,self.v.manual_ready_move)
        self.manual_word('confirmar',.6)
        self.manual_word('uno')
        self.assertRaises(ValueError,self.v.manual_ready_move)
        _,result=self.manual_word('confirmar')
        self.assertTrue(result);self.assertEqual(self.v.manual_ready_move(),'e2e4')
    def test_fallback_cancels_stale_confirmation_and_blocks_return(self):
        self.manual_propose()
        self.assertRaises(ValueError,self.v.set_mode,'auto')
        ticket,_=self.manual_word('confirmar')
        self.c.revision+=1
        self.assertRaises(ValueError,self.v.manual_ready_move)
        self.assertIsNone(self.v.result(ticket,dict(kind=2,label='confirmar',confidence=1)))
        self.stable()
        self.v.set_mode('auto');self.assertEqual(self.v.mode,'auto')
    def test_fallback_ignores_noisy_camera_but_not_remote_expected(self):
        self.v.set_mode('fallback');self.c.rival=True
        self.assertRaises(ValueError,self.v.start)
        self.c.expected='e2e4';self.v.start()
        self.assertTrue(self.v.manual_ack);self.assertEqual(self.v.proposed,'e2e4')
        self.frame(after('d2d4'),'d2d4',False);self.v.refresh();self.assertTrue(self.v.active)
        self.manual_word('confirmar')
        self.c.expected='d2d4'
        self.assertRaises(ValueError,self.v.manual_ready_move)
    def test_fallback_correction_and_cancel(self):
        self.manual_propose();self.v.rewind();self.assertFalse(self.v.manual_ack)
        self.manual_word('tres');self.assertEqual(self.v.proposed,'e2e3')
        self.manual_word('cancelar');self.assertFalse(self.v.active)
    def test_fallback_promotion_explicit_choice(self):
        initial='....K...' + '.'*40+'P.......'+'....k...'
        self.c.board=Board(initial,tuple('a7a8'+p for p in 'qrbn'))
        self.v.set_mode('fallback');self.v.start()
        for w in ('alfa','siete','alfa','ocho'):self.manual_word(w)
        self.assertEqual(self.v.phase,'proposal');self.assertFalse(self.v.manual_ack)
        self.v.choose('n');self.v.authorize()
        self.manual_word('confirmar')
        self.assertEqual(self.v.manual_ready_move(),'a7a8n')
    def test_radio_only_commits_once(self):
        from voice_radio import process_result
        self.manual_propose()
        calls=[]
        def commit(source):
            calls.append((source,self.v.manual_ready_move()));self.v.complete()
        self.c.confirm_with_feedback=commit
        ticket,_=self.manual_word('confirmar',process=lambda t,e:process_result(self.c,self.v,t,e))
        process_result(self.c,self.v,ticket,dict(kind=2,label='confirmar',confidence=1))
        self.assertEqual(calls,[('voice-manual','e2e4')])
    def test_protocol(self):
        self.assertEqual(decode(PACKET.pack(b'V\x01',2,3,7,10,999,265,700,4000,24000))['label'],'tres')

if __name__=='__main__':unittest.main()



class CaptureDurationTests(unittest.TestCase):
    def test_legacy_and_guided_packet_compatibility(self):
        from edge_voice.voice_ble_protocol import capture_duration
        for code,ms,expected in [(0,0,1.5),(1,0,3.0),(1,4000,4.0)]:
            event=decode(PACKET.pack(b'V\x01',0,3,1,code,0,ms,0,0,0))
            self.assertEqual(capture_duration(event),expected)
        for ms,expected in [(0,3.0),(4000,4.0)]:
            event=decode(PACKET.pack(b'V\x01',4,3,1,255,0,ms,0,0,0))
            self.assertEqual(capture_duration(event),expected)
        self.assertEqual(capture_duration({'kind':2,'ms':2600}),3.0)

    def test_late_ack_never_extends_listening(self):
        t=[100.0]
        core=Core(lambda:t[0])
        v=HybridVoice(core,lambda:t[0],'fallback')
        v.set_link(True,'OK',True,4)
        v.start();t[0]+=3
        ticket=v.claim();self.assertIsNotNone(ticket)
        v.capture_started(ticket,4,t[0]-5)
        self.assertEqual(v.status()['phase'],'processing')
        self.assertEqual(v.status()['capture_seconds'],0)
