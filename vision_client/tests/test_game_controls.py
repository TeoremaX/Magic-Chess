import os,sys,threading,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from game_controls import options,perform,azure_post
from hardware_menu import Menu,ITEMS
from fastapi import HTTPException
import chess
from types import SimpleNamespace
class Controls(unittest.TestCase):
    def make(self,mode='azure',moves=('e2e4','e7e5'),**extra):
        return dict(mode=mode,revision=2,match=dict(game='test',board='board_01',color='white'),moves=list(moves),outcome=None,page=2,**extra)
    def test_action_visibility(self):
        s=self.make();self.assertEqual(options(s),['resign','offer_draw'])
        s['match']['draw_offer_by']='board_02';self.assertEqual(options(s),['resign','accept_draw','decline_draw'])
        s['match']['draw_offer_by']='board_01';self.assertEqual(options(s),['resign','cancel_draw'])
        s['moves']=[];self.assertEqual(options(s),['abort'])
        s['match']['game']='';self.assertEqual(options(s),['cancel'])
        s['outcome']='*';self.assertEqual(options(s),[])
        s=self.make('lichess');s['match']['draw_offer_by']='black';self.assertEqual(options(s),['resign','accept_draw','decline_draw'])
    def test_local_and_busy(self):
        s=self.make('local');self.assertEqual(options(s),['resign','agree_draw'])
        s['action_busy']=True;self.assertEqual(options(s),[])
    def test_physical_menu_double_confirmation(self):
        s=self.make();s['game_actions']=options(s)
        m=Menu();m.event('rotate',1,s);self.assertEqual(m.phase,'browse')
        m.event('rotate',-1,s);self.assertEqual(m.idx,len(ITEMS)+1)
        m.event('confirm',0,s);self.assertEqual(m.phase,'confirm');self.assertFalse(m.yes)
        # Default is cancel.
        self.assertEqual(m.event('confirm',0,s),('handled',None));self.assertEqual(m.phase,'browse')
        m.event('confirm',0,s);m.event('rotate',1,s)
        self.assertEqual(m.event('confirm',0,s),('game_action',('offer_draw',(2,'azure','test'))))
    def test_azure_owner_auth_required(self):
        with patch('game_controls.requests.post',return_value=Mock(status_code=403,ok=False)) as post:
            with self.assertRaises(HTTPException) as ctx:azure_post('/api/games/test/resign',{'board_id':'board_01'})
            self.assertEqual(ctx.exception.status_code,403)
            self.assertIn('propietaria',ctx.exception.detail)
    def test_azure_actions_use_authoritative_https(self):
        s=self.make();link=object();core=SimpleNamespace(reset_lock=threading.Lock(),lock=threading.RLock(),status=lambda:s,azure=link,lichess=None,BOARD_ID='board_01',action_busy=False,azure_receive=Mock())
        response={'status':'active','draw_offer_by':'board_01','draw_status':'pending'}
        with patch('game_controls.requests.post',return_value=Mock(status_code=200,ok=True,json=lambda:response)) as post,patch('game_controls.session_token','session-test'):
            result=perform(core,'offer_draw',(2,'azure','test'))
            self.assertTrue(result['ok'])
            self.assertEqual(post.call_args.kwargs['headers']['Authorization'],'Bearer session-test')
            self.assertTrue(post.call_args.args[0].endswith('/api/games/test/draw/offer'))
            core.azure_receive.assert_called_once_with(link,response)
            self.assertFalse(core.action_busy)
        with self.assertRaises(HTTPException):perform(core,'resign',(1,'azure','test'))
    def test_local_persists_result(self):
        s=self.make('local');core=SimpleNamespace(reset_lock=threading.Lock(),lock=threading.RLock(),status=lambda:s,azure=None,lichess=None,board=chess.Board(),gate=Mock(),save=Mock(),action_busy=False)
        perform(core,'agree_draw',(2,'local','test'))
        self.assertEqual(core.local_result,'1/2-1/2');core.save.assert_called_once()
