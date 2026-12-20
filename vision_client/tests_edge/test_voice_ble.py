import sys,unittest,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'edge_voice'))
from voice_ble_protocol import PACKET,command,decode
class VoiceBLE(unittest.TestCase):
    def packet(self,kind=0,flags=1,request=42,code=255,conf=0,ms=0,rms=0,peak=0,samples=0):
        return PACKET.pack(b'V\x01',kind,flags,request,code,conf,ms,rms,peak,samples)
    def test_wire_size(self):
        self.assertEqual(PACKET.size,19)
        self.assertEqual(command('r',42),b'r*\x00\x00\x00')
        self.assertEqual(command('s',0xffffffff),b's\xff\xff\xff\xff')
        for args in [('x',1),('s',0),('r',0x100000000)]:
            with self.assertRaises(ValueError):command(*args)
    def test_diagnostic(self):
        s=decode(self.packet());self.assertEqual(s['request'],42)
        self.assertTrue(s['pdm']);self.assertFalse(s['model'])
        d=decode(self.packet(kind=1,rms=250,peak=1100,samples=24000))
        self.assertEqual((d['rms'],d['peak'],d['samples']),(250,1100,24000))
    def test_recognition(self):
        d=decode(self.packet(kind=2,flags=3,code=4,conf=934,ms=34,samples=24000))
        self.assertEqual(d['label'],'eco');self.assertEqual(d['confidence'],.934)
        self.assertEqual(d['ms'],34)
    def test_invalid(self):
        for bad in [b'',self.packet()[:-1],self.packet(kind=9),self.packet(flags=4),self.packet(conf=1001),self.packet(kind=2,flags=3,code=20,samples=24000),self.packet(kind=1,samples=123),self.packet(kind=2,flags=1,code=0,samples=24000)]:
            self.assertIsNone(decode(bad))

    def test_guided_extension(self):
        self.assertFalse(decode(self.packet())['guided'])
        self.assertTrue(decode(self.packet(code=1))['guided'])
        self.assertEqual(decode(self.packet(kind=4,flags=3))['kind'],4)
        self.assertIsNone(decode(self.packet(kind=4,flags=0)))
        self.assertIsNone(decode(self.packet(kind=4,flags=3,samples=1)))
        self.assertEqual(command('g',42),b'g*\x00\x00\x00')
