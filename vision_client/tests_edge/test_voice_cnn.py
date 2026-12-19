import os,sys,struct,tempfile,unittest,subprocess,shutil
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'edge_voice'))
from dataset_store import LABELS
from features_v2 import extract
from temporal_cnn import initial,forward,gradient,quantized,restore,predict
from train_voice_cnn import export_header,norm,make_training,sweep

class CNNTest(unittest.TestCase):
    def test_gain_shift_robustness(self):
        t=np.arange(9000)/16000
        voice=(np.sin(2*np.pi*440*t)*np.hanning(len(t))*12000).astype(np.int16)
        a=np.pad(voice,(3000,12000))
        b=np.pad((voice*.25).astype(np.int16),(3500,11500))
        self.assertLess(float(np.mean(abs(extract(a)-extract(b)))),.08)
        self.assertTrue(np.all(extract(np.zeros(24000,np.int16))==0))

    def test_gradient(self):
        rng=np.random.default_rng(5);p=initial((4,4,5),20,rng)
        x=rng.normal(size=(2,32,24)).astype(np.float32);y=np.array([0,5])
        prob,cache=forward(x,p);d=prob.copy();d[np.arange(2),y]-=1;d/=2
        g=gradient(p,cache,d)
        for i in [0,2,4,6]:
            idx=np.unravel_index(np.argmax(abs(g[i])),g[i].shape);a=p[i]
            val=a[idx];eps=.001
            a[idx]=val+eps;plus=-np.log(forward(x,p)[0][np.arange(2),y]).mean()
            a[idx]=val-eps;minus=-np.log(forward(x,p)[0][np.arange(2),y]).mean()
            a[idx]=val
            self.assertAlmostEqual(float(g[i][idx]),float((plus-minus)/(2*eps)),delta=.003)

    def test_all_real_and_synthetic_weight(self):
        rng=np.random.default_rng(42)
        items=[(rng.integers(-3000,3000,24000,dtype=np.int16),l,'P01',s) for l in LABELS for s in ('pc','nrf52840')]
        synth=[(items[0][0],'alfa')]
        x,y,w,src=make_training(items,1,synth)
        self.assertEqual(len(y),2*len(items)+2)
        self.assertEqual(sum(src=='tts'),2)
        self.assertAlmostEqual(float(w[src=='tts'].sum()),.15,places=5)
        self.assertAlmostEqual(float(w[(src!='tts')&(y==0)].sum()),1,places=5)

    def test_threshold_uses_coverage(self):
        y=np.arange(20);p=np.eye(20)*.65+.35/20
        t,_,ok,chosen=sweep(p,y)
        self.assertTrue(ok);self.assertLess(t,.8);self.assertEqual(chosen['correct_command_rate'],1)

    @unittest.skipUnless(shutil.which('g++'),'g++ unavailable')
    def test_cpp_features_and_cnn(self):
        rng=np.random.default_rng(43)
        p=initial((16,24,32),20,rng);q,b=quantized(p);mean=rng.random(24,dtype=np.float32);inv=np.ones(24,np.float32)
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);src=ROOT/'firmware'/'voice_tinyml'
            for name in ['voice_features.h','voice_features_v2.h','voice_inference.h','voice_cnn.h']:shutil.copy(src/name,d)
            export_header(d/'voice_model.h',(16,24,32),mean,inv,q,b,.65,60)
            (d/'check.cpp').write_text('#define INPUT (0x0)\n#define PI 3.1415926535897932384626433832795\n#include "voice_inference.h"\n#include <cstdio>\nint main(){static int16_t pcm[24000];static float f[32*24];if(fread(pcm,2,24000,stdin)!=24000)return 2;vc2::features(pcm,f);fwrite(f,4,32*24,stdout);float c;int i=predict_voice(pcm,c);fwrite(&i,4,1,stdout);fwrite(&c,4,1,stdout);}')
            exe=d/'check';subprocess.run(['g++','-O2','-std=c++17',str(d/'check.cpp'),'-o',str(exe)],check=True)
            test=[rng.integers(-3000,3000,24000,dtype=np.int16),np.zeros(24000,np.int16)]
            t=np.arange(9000)/16000
            for scale,shift in [(12000,1200),(400,5000)]:
                tone=(np.sin(2*np.pi*563*t)*np.hanning(len(t))*scale).astype(np.int16)
                test.append(np.pad(tone,(shift,24000-shift-len(tone))))
            for pcm in test:
                f=extract(pcm)
                out=subprocess.check_output([str(exe)],input=pcm.astype('<i2').tobytes())
                fc=np.frombuffer(out[:32*24*4],dtype='<f4').reshape(32,24);idx,conf=struct.unpack('<if',out[32*24*4:])
                self.assertLess(float(np.max(abs(f-fc))),.005)
                prob=predict(norm(f[None],mean,inv),restore(q,b))[0]
                self.assertEqual(idx,int(prob.argmax()));self.assertAlmostEqual(conf,float(prob.max()),delta=.001)
if __name__=='__main__':unittest.main()
