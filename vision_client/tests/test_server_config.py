import sys,os,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from server_config import DEFAULTS,profile,https_origin,certificate
from settings_api import FIELDS,validate_settings,test_profile as probe
from azure_link import get_json
from game_controls import azure_post
class Profiles(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(https_origin('https://Example.org:8443/'),'https://example.org:8443')
        for url in ('http://a','https://a/api','https://a?q=x','https://user:pw@a','https://a:100000','https://a/#token','https://'):
            with self.assertRaises(ValueError):https_origin(url)
    def test_profile(self):
        p=profile({**DEFAULTS,'VISION_REMOTE_HOST':'broker.example.org','VISION_REMOTE_PORT':'9999'})
        self.assertEqual(p['VISION_REMOTE_PORT'],'9999')
        for port in ['-1','65536','abc','0']:
            with self.assertRaises(ValueError):profile({**DEFAULTS,'VISION_REMOTE_PORT':port})
        self.assertIs(certificate('',optional=True),True)
        with self.assertRaises(ValueError):certificate('no-such-ca-file.crt')
    def test_change_detection(self):
        p,changed=validate_settings({'VISION_REMOTE_HOST':'other.example.org','VISION_REMOTE_HTTPS_URL':'https://api.example.org'},dict(FIELDS),'board_01')
        self.assertTrue(changed)
        self.assertEqual(p['VISION_REMOTE_HOST'],'other.example.org')
        with self.assertRaises(ValueError):validate_settings({'VISION_REMOTE_USER':'board_02'},dict(FIELDS),'board_01')
        with self.assertRaises(ValueError):validate_settings({'unknown':'value'},dict(FIELDS),'board_01')
    def test_new_url_read_and_write(self):
        ok=Mock(status_code=200,json=lambda:{'status':'ok'})
        with patch.dict(os.environ,{'VISION_REMOTE_HTTPS_URL':'https://new.example.org:8443','VISION_REMOTE_HTTPS_CA':''}),patch('azure_link.requests.get',return_value=ok) as get,patch('game_controls.requests.post',return_value=ok) as post:
            self.assertEqual(get_json('/api/health'),{'status':'ok'})
            azure_post('/api/test',{'board_id':'board_01'})
            self.assertEqual(get.call_args.args[0],'https://new.example.org:8443/api/health')
            self.assertEqual(post.call_args.args[0],'https://new.example.org:8443/api/test')
            for call in (get.call_args,post.call_args):
                self.assertIs(call.kwargs['verify'],True);self.assertIs(call.kwargs['allow_redirects'],False)
    def test_probe_never_sends_credentials(self):
        p={**DEFAULTS,'VISION_REMOTE_HTTPS_URL':'https://new.example.org','VISION_REMOTE_HOST':'new.example.org','VISION_REMOTE_PORT':'9883'}
        with patch('settings_api.requests.get',return_value=Mock(status_code=200,json=lambda:{'status':'ok'})) as get,patch('settings_api.certificate',return_value=True),patch('settings_api.ssl.create_default_context') as ctx,patch('settings_api.socket.create_connection') as connect:
            d=probe(p);self.assertTrue(d['https_ok']);self.assertTrue(d['mqtt_tls_ok'])
            self.assertNotIn('headers',get.call_args.kwargs)
            self.assertEqual(connect.call_args.args[0],('new.example.org',9883))
            self.assertEqual(ctx.return_value.wrap_socket.call_args.kwargs['server_hostname'],'new.example.org')
