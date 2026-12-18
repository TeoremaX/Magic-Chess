import os
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from analysis_api import permitted, snapshot, positions_for, evaluate, register_analysis
from fastapi import FastAPI, HTTPException

try:
    import chess
    import chess.engine
except ImportError:
    chess = None


class PolicyTests(unittest.TestCase):
    def core(self):
        board = Mock(); board.copy.return_value = object()
        return SimpleNamespace(lock=threading.RLock(), switching=False, board=board,
            status=lambda: dict(revision=7, mode='engine', outcome=None),
            app=FastAPI(), auth=lambda: None)

    def test_remote_active_no_assistance(self):
        for mode in ('remote','lichess'):
            self.assertFalse(permitted(mode,None))
            self.assertTrue(permitted(mode,'1-0'))
        self.assertTrue(permitted('engine',None))
        self.assertTrue(permitted('local',None))

    def test_copy_and_stale_revision(self):
        core=self.core()
        self.assertIs(snapshot(core,7)[1],core.board.copy.return_value)
        core.board.copy.assert_called_once_with(stack=True)
        with self.assertRaises(HTTPException) as ctx: snapshot(core,6)
        self.assertEqual(ctx.exception.status_code,409)
        core.switching=True
        with self.assertRaises(HTTPException): snapshot(core,7)

    def test_routes_registered(self):
        core=self.core();register_analysis(core)
        routes={r.path:r for r in core.app.routes}
        self.assertIn('/api/analysis/history',routes)
        self.assertIn('/api/analysis/evaluate',routes)
        self.assertTrue(routes['/api/analysis/evaluate'].dependencies)
        core.status=lambda:dict(revision=7,mode='lichess',outcome=None)
        with self.assertRaises(HTTPException) as ctx:
            routes['/api/analysis/evaluate'].endpoint(revision=7,ply=0)
        self.assertEqual(ctx.exception.status_code,403)

@unittest.skipIf(chess is None,'python-chess no instalado en este entorno')
class ChessTests(unittest.TestCase):
    def tearDown(self):
        evaluate.cache_clear()

    def test_review_legal_positions_and_no_mutation(self):
        b=chess.Board()
        b.push_uci('e2e4');b.push_uci('e7e5');b.push_uci('g1f3')
        before=b.fen();p=positions_for(b)
        self.assertEqual(len(p),4)
        self.assertEqual(p[0]['fen'],chess.Board().fen())
        self.assertEqual(p[3]['san'],'Nf3')
        self.assertEqual(p[3]['fen'],before)
        self.assertEqual(b.fen(),before)
        self.assertEqual(len(b.move_stack),3)

    def test_white_perspective_and_cache(self):
        fake=Mock();fake.options={'Threads':None,'Hash':None}
        fake.analyse.return_value={'score':chess.engine.PovScore(chess.engine.Cp(125),chess.BLACK),'depth':12,'pv':[chess.Move.from_uci('e7e5')]}
        cm=Mock();cm.__enter__=Mock(return_value=fake);cm.__exit__=Mock(return_value=False)
        with patch('chess.engine.SimpleEngine.popen_uci',return_value=cm) as start:
            p=evaluate('engine',chess.Board().fen(),('e2e4',))
            self.assertEqual(p['cp'],-125);self.assertEqual(p['best'],'e5')
            self.assertEqual(p,evaluate('engine',chess.Board().fen(),('e2e4',)))
            start.assert_called_once()

    def test_mate_terminal_without_engine(self):
        with patch('chess.engine.SimpleEngine.popen_uci') as start:
            p=evaluate('no-engine',chess.Board().fen(),('f2f3','e7e5','g2g4','d8h4'))
        start.assert_not_called();self.assertTrue(p['terminal']);self.assertEqual(p['winner'],'black')
        self.assertEqual(p['result'],'0-1')

if __name__=='__main__':unittest.main()
