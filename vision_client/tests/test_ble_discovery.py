import os,sys,unittest
from types import SimpleNamespace
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'server'),str(ROOT)]
from ble_common import select_device,matches_role
from ble_protocol import ENCODER_NAME,ENCODER_SVC,DISPLAY_NAME,DISPLAY_SVC
from start_magic_chess import child_environment,ADDRESS_KEYS

def observation(addr,name=None,services=(),advertised=None):
    return SimpleNamespace(address=addr,name=name),SimpleNamespace(local_name=advertised,service_uuids=list(services))

class DiscoveryTests(unittest.TestCase):
    def test_windows_uuid_without_name_and_changed_address(self):
        for addr in ('58:E6:C5:14:2C:9E','11:22:33:44:55:66'):
            items=[observation('noise','watch'),observation(addr,services=(ENCODER_SVC.upper(),))]
            self.assertEqual(select_device(items,ENCODER_NAME,ENCODER_SVC).address,addr)
    def test_name_without_uuid(self):
        self.assertEqual(select_device([observation('A',advertised=DISPLAY_NAME)],DISPLAY_NAME,DISPLAY_SVC).address,'A')
    def test_never_select_first_of_two_boards(self):
        with self.assertRaisesRegex(RuntimeError,'varios'):
            select_device([observation('A',services=(ENCODER_SVC,)),observation('B',services=(ENCODER_SVC,))],ENCODER_NAME,ENCODER_SVC)
    def test_pin_strict_and_case_insensitive(self):
        items=[observation('AA:BB',services=(ENCODER_SVC,)),observation('CC:DD',services=(ENCODER_SVC,))]
        self.assertEqual(select_device(items,ENCODER_NAME,ENCODER_SVC,'aa:bb').address,'AA:BB')
        with self.assertRaisesRegex(RuntimeError,'direccion fijada'):
            select_device(items,ENCODER_NAME,ENCODER_SVC,'EE:FF')
    def test_missing_and_duplicate_observation(self):
        with self.assertRaisesRegex(RuntimeError,'No se encuentra'):
            select_device([observation('A','watch')],ENCODER_NAME,ENCODER_SVC)
        pair=observation('A',services=(ENCODER_SVC,))
        self.assertEqual(select_device([pair,pair],ENCODER_NAME,ENCODER_SVC).address,'A')
    def test_auto_environment_does_not_change_config(self):
        original={key:'old' for key in ADDRESS_KEYS}
        original['VISION_TOKEN']='keep'
        automatic=child_environment(True,original)
        self.assertTrue(all(automatic[k]=='' for k in ADDRESS_KEYS))
        self.assertTrue(all(original[k]=='old' for k in ADDRESS_KEYS))
        self.assertEqual(child_environment(False,original)[ADDRESS_KEYS[0]],'old')
        self.assertEqual(automatic['VISION_TOKEN'],'keep')
