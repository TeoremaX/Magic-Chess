import os,sys,unittest,threading
from collections import deque
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'server'))
from hardware_menu import Menu,menu_frame,profile,signature,ITEMS
from menu_app import handle,run_reset

def state(**extra):
    return {'revision':3,'mode':'local','match':{},'page':0,'sending':False,'outcome':None,**extra}

class MenuTests(unittest.TestCase):
    def test_enter_and_back(self):
        m=Menu();s=state(page=2)
        self.assertEqual(m.event('rotate',1,s),('handled',None))
        self.assertEqual(m.view()['selected'],'VOLVER')
        self.assertEqual(m.event('confirm',0,s),('page',0))
        self.assertIsNone(m.view())
    def test_double_confirmation(self):
        m=Menu();s=state();m.open(s)
        m.event('rotate',1,s);m.event('confirm',0,s)
        self.assertEqual(m.view()['selected'],'CANCELAR')
        self.assertEqual(m.event('confirm',0,s),('handled',None))
        m.event('confirm',0,s);m.event('rotate',1,s)
        act,data=m.event('confirm',0,s)
        self.assertEqual(act,'reset')
        self.assertEqual(data[0]['mode'],'local');self.assertEqual(m.phase,'busy')
        self.assertEqual(m.event('confirm',0,s),('handled',None))
    def test_engine(self):
        m=Menu();s=state();m.open(s)
        m.event('rotate',1,s);m.event('rotate',1,s);m.event('confirm',0,s);m.event('rotate',1,s)
        self.assertEqual(m.event('confirm',0,s)[1][0]['mode'],'engine')
    def test_engine_black(self):
        m=Menu();s=state();m.open(s)
        m.event('rotate',ITEMS.index('STOCKFISH N'),s);m.event('confirm',0,s);m.event('rotate',1,s)
        act,data=m.event('confirm',0,s)
        self.assertEqual(act,'reset')
        self.assertEqual(data[0]['mode'],'engine')
        self.assertEqual(data[0]['color'],'black')
    def test_online_protect(self):
        for s in [state(mode='remote'),state(mode='lichess'),state(sending=True)]:
            m=Menu();m.open(s);m.event('rotate',1,s);m.event('confirm',0,s)
            self.assertEqual(m.phase,'error')
    def test_stale(self):
        m=Menu();s=state();m.open(s)
        self.assertEqual(m.event('confirm',0,state(revision=4)),('page',0))
    def test_profiles(self):
        with self.assertRaises(ValueError):profile('remote',{})
        with self.assertRaises(ValueError):profile('lichess',{'VISION_LICHESS_USER':'u','VISION_LICHESS_TOKEN':'secret'})
        self.assertEqual(profile('remote',{'VISION_REMOTE_HOST':'broker','VISION_MENU_REMOTE_GAME':'abc','VISION_MENU_REMOTE_PEER':'board_02'})['game'],'abc')
        self.assertEqual(profile('lichess',{'VISION_LICHESS_USER':'u','VISION_LICHESS_TOKEN':'secret','VISION_MENU_LICHESS_GAME':'Abc12345'})['mode'],'lichess')
    def test_frames(self):
        m=Menu();s=state();m.open(s)
        for i in range(5):
            m.idx=i
            f=menu_frame(m.view())
            self.assertTrue(f.startswith('MC3|'))
            self.assertEqual(len(f.strip().split('|')),9)
            self.assertLess(len(f.encode()),240)
            self.assertTrue(f.isascii())
        m.fail('próblema|una\ncosa')
        f=menu_frame(m.view())
        self.assertEqual(len(f.strip().split('|')),9)
    def test_handler_and_reset(self):
        class Core:
            BOARD_ID='board_01'
            lock=threading.RLock()
            reset_lock=threading.Lock()
            seen_ids=deque(maxlen=256)
            page=0
            switching=False
            nconfirm=0
            nreset=0
            rev=3
            def status(self):return state(page=self.page,revision=self.rev)
            def confirm_with_feedback(self,source):self.nconfirm+=1
            def Reset(self,**kwargs):return kwargs
            def do_reset(self,req):self.nreset+=1;self.rev+=1
        c=Core();m=Menu()
        def event(id,typ,delta):
            handle(c,m,{'board_id':'board_01','event_type':typ,'delta':delta,'id':str(id)})
        event(1,'confirm',0);event(1,'confirm',0)
        self.assertEqual(c.nconfirm,1)
        event(2,'rotate',-1);event(3,'rotate',1);event(4,'confirm',0)
        self.assertEqual(c.nconfirm,1);self.assertEqual(m.phase,'confirm')
        event(5,'rotate',1)
        with patch('menu_app.threading.Thread') as t:
            event(6,'confirm',0)
            t.assert_called_once()
            args=t.call_args.kwargs['args']
            run_reset(*args)
        self.assertEqual(c.nreset,1);self.assertEqual(m.phase,'closed');self.assertEqual(c.page,0)
    def test_reset_stale_rejected(self):
        class Core:
            lock=threading.RLock()
            reset_lock=threading.Lock()
            switching=False
            def status(self):return state(revision=4)
            def do_reset(self,req):raise AssertionError('must not reset')
        m=Menu();m.open(state());m.phase='busy'
        run_reset(Core(),m,profile('local'),signature(state()))
        self.assertEqual(m.phase,'error')
if __name__=='__main__':unittest.main()
