import os,sys,struct,tempfile,unittest,subprocess,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'server'),str(ROOT/'edge_voice')]
import numpy as np
from ble_protocol import decode_event,display_chunks
from dataset_store import save,rows,counts,counts_by_source,wav_bytes,validate_wav,LABELS,SPEAKERS,target,CORE_SPEAKERS,nrf_target
from features import extract,INPUT
from voice_command import VoiceCommand
from train_voice import quantize,infer_q,export_header

class EdgeTests(unittest.TestCase):
    def test_event(self):
        for typ,delta,event in [(1,0,'confirm'),(2,-1,'rotate'),(2,1,'rotate')]:
            self.assertEqual(decode_event(struct.pack('<2sBbII',b'MC',typ,delta,0xabcd,2)),dict(event_type=event,delta=delta,id='0000abcd-2'))
        self.assertIsNone(decode_event(b'bad'))
        self.assertIsNone(decode_event(struct.pack('<2sBbII',b'MC',1,1,1,2)))
        self.assertIsNone(decode_event(struct.pack('<2sBbII',b'MC',1,0,1,0)))
    def test_chunks(self):
        frame='MC2|CONFIRMA|BLANCAS|N|g1f3|PROPUESTA|2|0|LOCAL|OK|OK|--|0\n'
        chunks=display_chunks(frame)
        self.assertTrue(all(len(c)<=20 for c in chunks))
        self.assertEqual(b''.join(chunks),b'\n'+frame.encode())
    def test_dataset(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); raw=wav_bytes(b'\x00'*48000)
            self.assertEqual(len(validate_wav(raw)),48000)
            self.assertEqual(sum(target(l,p) for p in CORE_SPEAKERS for l in LABELS),548)
            self.assertEqual(nrf_target("alfa","P05"),3)
            for p in ['P01','P05','P06']:save(raw,p,'alfa','pc',root)
            self.assertEqual([r['split'] for r in rows(root)],['train','validation','test'])
            self.assertEqual(counts(root)['P01']['alfa'],1)
            save(raw,'P01','alfa','nrf52840',root)
            self.assertEqual(counts_by_source('pc',root)['P01']['alfa'],1)
            self.assertEqual(counts_by_source('nrf52840',root)['P01']['alfa'],1)
            with self.assertRaises(ValueError):save(raw,'../p','alfa','pc',root)
            with self.assertRaises(ValueError):validate_wav(b'bad')
    def test_serial_capture(self):
        from record_nrf import capture
        from unittest.mock import Mock
        p=Mock();p.readline.side_effect=[b'PDM OK\n',b'MCWAV 48000\r\n'];p.read.side_effect=[b'\x00'*22000,b'\x00'*26000]
        self.assertEqual(validate_wav(capture(p)),b'\x00'*48000)
        p.write.assert_called_once_with(b'r')
    def test_serial_readiness(self):
        from record_nrf import wait_ready
        from unittest.mock import Mock,patch
        p=Mock();p.readline.side_effect=[b'NRF52840 OK\n',b'PDM OK | muestras=0 | formato=MCWAV\n',b'PDM OK | muestras=256 | formato=MCWAV\n']
        wait_ready(p)
        p.write.assert_called_once_with(b's')
        p=Mock();p.readline.return_value=b'PDM ERROR | muestras=0 | formato=MCWAV'
        with self.assertRaises(RuntimeError):wait_ready(p)
        p=Mock();p.readline.return_value=b'PDM OK | Muestras: 256 | Pico: 33'
        with patch('record_nrf.time.monotonic',side_effect=[0,0,20]):
            with self.assertRaisesRegex(RuntimeError,'MCWAV'):wait_ready(p)
    def test_voice(self):
        v=VoiceCommand()
        self.assertEqual(v.feed('eco',.4),('repetir',None))
        self.assertEqual(v.feed('confirmar'),('faltan coordenadas',None))
        for word in ['eco','dos','eco','cuatro']:v.feed(word)
        self.assertEqual(v.feed('confirmar'),('propuesta','e2e4'))
        v.feed('alfa');v.feed('cancelar');self.assertEqual(v.words,[])
    @unittest.skipUnless(shutil.which('g++'),'g++ unavailable')
    def test_cpp_features_and_inference(self):
        rng=np.random.default_rng(42); pcm=rng.integers(-3000,3000,24000,dtype=np.int16)
        f=extract(pcm)
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); src=ROOT/'firmware'/'voice_tinyml'
            for name in ['voice_features.h','voice_inference.h']:shutil.copy(src/name,d)
            q=quantize([rng.normal(0,.01,(INPUT,64)),rng.normal(0,.1,(64,32)),rng.normal(0,.1,(32,6))])
            bs=[np.zeros(n,np.float32) for n in [64,32,6]]
            mean=np.zeros(INPUT,np.float32);inv=np.ones(INPUT,np.float32)
            export_header(d/'voice_model.h',list('abcdef'),mean,inv,q,bs)
            (d/'check.cpp').write_text('#define INPUT (0x0)\n#define PI 3.1415926535897932384626433832795\n#include "voice_inference.h"\n#include <cstdio>\nint main(){static int16_t pcm[24000];static float f[vc::FEATURE_COUNT];if(fread(pcm,2,24000,stdin)!=24000)return 2;vc::features(pcm,f);fwrite(f,4,vc::FEATURE_COUNT,stdout);float c;int i=predict_voice(pcm,c);fwrite(&i,4,1,stdout);fwrite(&c,4,1,stdout);}')
            exe=d/'check';subprocess.run(['g++','-O2','-std=c++17',str(d/'check.cpp'),'-o',str(exe)],check=True)
            out=subprocess.check_output([str(exe)],input=pcm.astype('<i2').tobytes())
            fc=np.frombuffer(out[:INPUT*4],dtype='<f4');idx,confidence=struct.unpack('<if',out[INPUT*4:])
            error=float(np.max(np.abs(f-fc)));print('max feature error:',error)
            self.assertLess(error,.002)
            p=infer_q(f[None,:],mean,inv,q,bs)[0]
            self.assertEqual(idx,int(p.argmax()));self.assertAlmostEqual(confidence,float(p.max()),places=5)
if __name__=='__main__':unittest.main()
