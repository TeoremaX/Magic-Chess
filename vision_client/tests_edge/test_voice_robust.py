import sys,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'edge_voice'))
from voice_noise import mix,stress_items
from train_voice_cnn import make_training,paired_sweep
from live_report import summarize
from dataset_store import LABELS

class RobustVoiceTest(unittest.TestCase):
    def test_mix_and_no_leakage(self):
        pcm=np.full(24000,3000,np.int16);bg=np.arange(24000,dtype=np.int16)%200
        a=mix(pcm,bg,np.random.default_rng(42),12)
        b=mix(pcm,bg,np.random.default_rng(42),12)
        self.assertTrue(np.array_equal(a,b))
        self.assertEqual(a.dtype,np.int16);self.assertEqual(a.shape,(24000,))
        self.assertFalse(np.array_equal(pcm,a))
        self.assertTrue(np.all(pcm==3000))
        data=[(pcm,'alfa','P05','nrf52840'),(bg,'ruido','P05','nrf52840')]
        st=stress_items(data)
        self.assertFalse(np.array_equal(st[0][0],pcm))
        self.assertTrue(np.array_equal(st[1][0],bg))
        self.assertEqual(st[0][1:],data[0][1:])

    def test_robust_keeps_originals_and_weights(self):
        rng=np.random.default_rng(1)
        items=[(rng.integers(-3000,3000,24000,dtype=np.int16),l,'P01','nrf52840') for l in LABELS]
        X,y,w,src=make_training(items,2,[],robust=True)
        self.assertEqual(len(X),len(items)*3)
        for i in range(len(LABELS)):self.assertAlmostEqual(float(w[y==i].sum()),1,places=5)
        base,*_=make_training(items,2,[],robust=False)
        self.assertTrue(np.array_equal(X[::3],base[::3]))

    def test_paired_gate_uses_both_conditions(self):
        y=np.arange(20);clean=np.eye(20)*.87+.13/20
        good,opt=paired_sweep(clean,clean,y)
        self.assertTrue(good['ok']);self.assertGreaterEqual(good['threshold'],.8)
        bad=clean.copy();bad[-1]=0;bad[-1,0]=1
        fail,_=paired_sweep(clean,bad,y)
        self.assertFalse(fail['ok'])
        self.assertGreater(fail['noisy']['false_trigger_on_negatives'],0)

    def test_live_metrics_negative_and_wrong(self):
        rows=[dict(expected=x,predicted=y,confidence=.95,rms=100,ms=200,mode='guided')
              for x,y in [('eco','eco'),('dos','desconocido'),('ocho','foxtrot'),('ruido','desconocido'),('desconocido','desconocido')]]
        r=summarize(rows)
        self.assertEqual(r['exact'],2)
        self.assertEqual(r['correct_commands'],1)
        self.assertEqual(r['rejected_commands'],1)
        self.assertEqual(r['wrong_commands'],1)
        self.assertEqual(r['safe_negatives'],2)
        self.assertEqual(r['accepted_command_precision'],.5)
if __name__=='__main__':unittest.main()
