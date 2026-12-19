import sys,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'edge_voice'))
import numpy as np
from dataset_store import save,rows,wav_bytes
from audit_dataset import audit
from train_voice import recorder_gain,participant_stats,export_header,quantize,INPUT
class AuditTest(unittest.TestCase):
    def tone(self,i,amp=1000):
        t=np.arange(24000)/16000
        return wav_bytes((amp*np.sin(2*np.pi*(170+i*13)*t)).astype('<i2').tobytes())
    def test_preserves_unequal_counts_and_originals(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'data';dest=Path(d)/'clean'
            for i in range(10):save(self.tone(i),'P01','alfa','nrf52840',root)
            for i in range(10,16):save(self.tone(i),'P02','alfa','pc',root)
            save(self.tone(0),'P01','alfa','nrf52840',root)  # exact duplicate
            save(self.tone(22),'P01','bravo','pc',root)
            save(self.tone(22),'P06','bravo','nrf52840',root)  # conflicting partition
            invalid=save(self.tone(23),'P01','eco','pc',root)
            (root/invalid['path']).write_bytes(b'bad')
            save(wav_bytes(b'\x00'*48000),'P01','uno','pc',root)
            save(wav_bytes(b'\x00'*48000),'P01','ruido','pc',root)
            save(self.tone(24,amp=15),'P02','dos','pc',root)
            old={p.relative_to(root):hashlib.sha256(p.read_bytes()).digest() for p in root.rglob('*') if p.is_file()}
            report=audit(root,dest)
            self.assertEqual(report['kept_rows'],18)
            self.assertEqual(report['excluded_reasons'],{'duplicado_exacto':1,'conflicto_pcm':2,'invalido':1,'voz_sin_variacion':1})
            clean=rows(dest)
            self.assertEqual(sum(r['speaker']=='P01' and r['label']=='alfa' for r in clean),10)
            self.assertEqual(sum(r['speaker']=='P02' and r['label']=='alfa' for r in clean),6)
            self.assertEqual(report['quality_flags']['volumen_bajo'],1)
            self.assertEqual({p.relative_to(root):hashlib.sha256(p.read_bytes()).digest() for p in root.rglob('*') if p.is_file()},old)
            self.assertTrue((dest/'audit_samples.csv').is_file())
            with self.assertRaises(ValueError):audit(root,dest)
            with self.assertRaises(ValueError):audit(root,root/'inside')
    def test_manual_exclusion_and_source_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'data';dest=Path(d)/'clean'
            a=save(self.tone(1),'P01','alfa','pc',root)
            save(self.tone(1),'P01','alfa','nrf52840',root)
            self.assertEqual(audit(root)['excluded_rows'],2)
            result=audit(root,dest,[a['path']])
            self.assertEqual(result['kept_rows'],1)
            self.assertEqual(rows(dest)[0]['source'],'nrf52840')
            self.assertEqual(len(rows(root)),2)
    def test_gain_and_actual_counts(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'recorder.ino';p.write_text('if(micOK)PDM.setGain(60);')
            self.assertEqual(recorder_gain(p),60)
            q=quantize([np.zeros((INPUT,2)),np.zeros((2,2)),np.zeros((2,2))])
            export_header(Path(d)/'voice_model.h',['alfa','uno'],np.zeros(INPUT),np.ones(INPUT),q,[np.zeros(2)]*3,.85,60)
            self.assertIn('#define VC_PDM_GAIN 60',(Path(d)/'voice_model.h').read_text())
            p.write_text('PDM.setGain(81);')
            with self.assertRaises(ValueError):recorder_gain(p)
        items=[(None,'alfa','P01','pc')]*10+[(None,'alfa','P02','nrf52840')]*6
        stats=participant_stats(items,['alfa'])
        self.assertEqual(stats['P01']['total'],10);self.assertEqual(stats['P02']['classes']['alfa'],6)
if __name__=='__main__':unittest.main()
