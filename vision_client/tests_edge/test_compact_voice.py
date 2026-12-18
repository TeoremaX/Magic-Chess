import os,sys,tempfile,unittest,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'edge_voice'),str(ROOT/'server')]
import numpy as np
from dataset_store import save,rows,wav_bytes,plan,set_collection_plan,SAMPLES,PILOT
from import_dataset import migrate
from train_voice import load,training_features,plain_features,fit_candidates,threshold_sweep,infer_q
from sklearn.preprocessing import StandardScaler
from ble_protocol import EncoderSequence,decode_event,live_input

class CompactVoiceTests(unittest.TestCase):
    def audio(self,i):
        # Distinct simulated tones, not a speech dataset. Tests pipeline only.
        t=np.arange(SAMPLES)/16000
        x=(1000*np.sin(2*np.pi*(200+35*i)*t)).astype('<i2')
        return wav_bytes(x.tobytes())
    def test_import_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'old';dst=Path(d)/'new';raw=self.audio(1)
            rec=save(raw,'P01','alfa','pc',src)
            self.assertEqual(migrate(src,dst,True),{'imported':1})
            self.assertEqual(rows(dst),[])
            self.assertEqual(migrate(src,dst),{'imported':1})
            self.assertEqual(migrate(src,dst),{'duplicate':1})
            self.assertEqual((src/rec['path']).read_bytes(),raw)
            self.assertEqual(rows(dst)[0]['source'],'pc')
            self.assertEqual(rows(dst)[0]['created_utc'],rec['created_utc'])
            self.assertEqual((dst/rows(dst)[0]['path']).read_bytes(),raw)
    def test_compact_plan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            cfg=plan(root)
            self.assertEqual(cfg['collection_plan'],'doble')
            self.assertEqual(len(cfg['core']),4)
            self.assertEqual(sum(sum(cfg['targets'][p].values()) for p in cfg['core']),548)
            self.assertEqual(sum(sum(cfg['nrf_targets'][p].values()) for p in cfg['core']),340)
            rec=save(self.audio(9),'P04','alfa','pc',root)
            raw=(root/rec['path']).read_bytes()
            self.assertIn('P04',plan(root)['core'])
            set_collection_plan('solo',root);cfg=plan(root)
            self.assertEqual(cfg['collection_plan'],'solo')
            self.assertEqual(cfg['core'],['P04','P05','P06'])
            self.assertEqual(sum(sum(cfg['targets'][p].values()) for p in cfg['core']),384)
            self.assertEqual(sum(sum(cfg['nrf_targets'][p].values()) for p in cfg['core']),256)
            set_collection_plan('compacto',root);cfg=plan(root)
            self.assertEqual(len(cfg['core']),4)
            self.assertEqual(sum(sum(cfg['targets'][p].values()) for p in cfg['core']),384)
            self.assertEqual(sum(sum(cfg['nrf_targets'][p].values()) for p in cfg['core']),212)
            with self.assertRaises(ValueError):set_collection_plan('no-existe',root)
            self.assertEqual(plan(root)['collection_plan'],'compacto')
            self.assertEqual(len(rows(root)),1)
            self.assertEqual((root/rec['path']).read_bytes(),raw)
            self.assertEqual(rows(root)[0]['split'],'train')
    def test_pipeline_and_separation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);n=0
            for label in PILOT:
                for p,src in [('P01','pc'),('P02','nrf52840'),('P05','nrf52840'),('P06','nrf52840')]:
                    n+=1;save(self.audio(n),p,label,src,root)
                n+=1;save(self.audio(n),'P05',label,'pc',root)
            data=load(root,PILOT,'mixed','nrf52840')
            self.assertEqual(len(data['train']),12);self.assertEqual(len(data['validation']),6);self.assertEqual(len(data['test']),6)
            self.assertEqual({x[3] for x in data['train']},{'pc','nrf52840'})
            X,y=training_features(data['train'],PILOT,2);self.assertEqual(len(y),36)
            self.assertEqual({x[2] for x in data['test']},{'P06'})
            scaler=StandardScaler().fit(X);mean=scaler.mean_.astype(np.float32);inv=(1/np.maximum(scaler.scale_,1e-4)).astype(np.float32)
            vx,vy=plain_features(data['validation']);best,trials=fit_candidates(X,y,vx,vy,mean,inv,2)
            prob=infer_q(vx,mean,inv,best['weights'],best['biases']);self.assertEqual(prob.shape,(6,6))
            np.testing.assert_allclose(prob.sum(axis=1),1,atol=1e-5)
            t,sweep,ok=threshold_sweep(prob,vy,np.unique(y));self.assertIn(t,[.8,.85,.9,.95]);self.assertEqual(len(trials),2)
    def test_stale_input(self):
        self.assertTrue(live_input({'bridge_event_time':100},now=101))
        self.assertFalse(live_input({'bridge_event_time':100},now=102))
        self.assertFalse(live_input({'bridge_event_time':float('nan')},now=101))
        self.assertTrue(live_input({})) # legacy
    def test_ble_order(self):
        s=EncoderSequence()
        def e(n,typ=2,delta=1):return decode_event(struct.pack('<2sBbII',b'MC',typ,delta,21,n))
        self.assertEqual(s.accept(e(1)),(True,0));self.assertEqual(s.accept(e(1)),(False,0))
        self.assertEqual(s.accept(e(3)),(True,1));self.assertEqual(s.accept(e(2)),(False,0))
        self.assertEqual(s.accept(e(4,1,0)),(True,0))
        s=EncoderSequence();s.accept(e(0xffffffff));self.assertEqual(s.accept(e(1)),(True,0))
if __name__=='__main__':unittest.main()
