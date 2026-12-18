import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from vision_state import Gate, conflicting_squares
class TestGate(unittest.TestCase):
    def setUp(self): self.t=100;self.g=Gate(lambda:self.t)
    def observe(self,seq,c='e2e4',owner='cam1'): self.g.observe(owner,seq,c,'test')
    def test_requires_stability_and_one_confirmation(self):
        self.observe(1);self.assertFalse(self.g.ready());self.t+=2;self.observe(2);self.assertTrue(self.g.ready());self.assertEqual(self.g.consume(),'e2e4');self.assertFalse(self.g.ready())
    def test_revision_invalidates_candidate(self):
        self.observe(1);self.t+=2;self.observe(2,'d2d4');self.assertFalse(self.g.ready());self.t+=2;self.observe(3,'d2d4');self.assertTrue(self.g.ready())
    def test_requires_distinct_frames(self):
        self.g.observe('cam1',1,'e2e4','test',frame=1);self.t+=2
        self.g.observe('cam1',2,'e2e4','test',frame=1);self.assertFalse(self.g.ready())
        self.g.observe('cam1',3,'e2e4','test',frame=2);self.assertTrue(self.g.ready())
    def test_inactive_cannot_confirm(self):
        self.g.observe('cam1',1,'e2e4','test',active=False);self.t+=2
        self.g.observe('cam1',2,'e2e4','test',active=False);self.assertFalse(self.g.ready());self.assertIsNone(self.g.candidate)
    def test_conflicting_squares(self):
        expected='.'*64; snapshot=list('?'*64);snapshot[12]='P';snapshot[28]='.'
        self.assertEqual(conflicting_squares(''.join(snapshot),expected),['e2'])
        self.assertEqual(conflicting_squares('?'*64,expected),[])
        with self.assertRaises(ValueError): conflicting_squares('invalid',expected)
    def test_timeout(self):
        self.observe(1);self.t+=5;self.assertFalse(self.g.ready());self.observe(2);self.assertFalse(self.g.ready())
    def test_pause(self):
        self.observe(1);self.t+=2;self.observe(2,None);self.assertFalse(self.g.ready())
    def test_reject_other_camera_and_old_sequence(self):
        self.observe(1)
        with self.assertRaises(ValueError):self.observe(2,owner='cam2')
        with self.assertRaises(ValueError):self.observe(1)
    def test_takeover_after_timeout(self):
        self.observe(1);self.t+=5;self.observe(1,owner='cam2');self.assertFalse(self.g.ready())
if __name__=='__main__':unittest.main()
