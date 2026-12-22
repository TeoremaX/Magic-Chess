"""Integration with the production referee. No network, motor or private profile."""
import io
import json
from unittest.mock import patch

import chess
import chess.pgn
import pytest
from fastapi.testclient import TestClient
import app
import game_archive as archive
from vision_state import Gate
from robot_bridge import RobotBridge


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ('revision','game_id','game_date','used_games','action_feedback','promotion',
              'confirmation','lichess_status','robot_slot','robot_skip','switching','local_result',
              'azure_result','lichess_result','robot_pending','expected','lichess_pending',
              'outbox','fault','action_busy','voice_controller','lichess','azure','remote'):
        monkeypatch.setattr(app,k,getattr(app,k))
    app.game_id, app.game_date = app.new_identity()
    app.used_games=set()
    app.action_busy=app.switching=False
    app.expected=app.lichess_pending=app.outbox=app.robot_pending=None
    app.local_result=app.lichess_result=app.azure_result=app.lichess=app.azure=app.remote=None
    app.voice_controller=None
    monkeypatch.setattr(app,'TOKEN','test-local')
    monkeypatch.setattr(app,'PATH',tmp_path/'state.json')
    monkeypatch.setattr(app,'board',chess.Board())
    monkeypatch.setattr(app,'match',{})
    monkeypatch.setattr(app,'mode','local')
    monkeypatch.setattr(app,'gate',Gate())
    monkeypatch.setattr(app,'robot',RobotBridge())
    c=TestClient(app.app,headers={'X-Magic-Token':'test-local'})
    yield c
    c.close()


def games(client):
    return client.get('/api/archive').json()['games']


def test_private_and_empty(client):
    assert TestClient(app.app).get('/api/archive').status_code==401
    app.save()
    assert games(client)==[]
    assert client.get('/api/archive/missing').status_code==404


def test_restart_reset_and_distinct_sessions(client):
    app.board.push_san("e4")
    app.expected="e7e5"
    app.save()
    original=app.game_id
    app.load()
    assert app.game_id==original and games(client)[0]['plies']==1
    app.expected=None
    app.do_reset(app.Reset(confirmed=True,mode="local"))
    assert games(client)[0]['current'] is False
    app.board.push_san("e4")
    app.save()
    assert len(games(client))==2
    app.board.push_san("e5")
    app.save()
    assert sorted(g['plies'] for g in games(client))==[1,2]


def test_legacy_recovery(client):
    app.PATH.write_text(json.dumps({'mode':'local','moves':['d2d4']}))
    app.load()
    assert len(games(client))==1
    app.PATH.with_suffix('.archive.sqlite3').unlink()
    app.load()
    assert games(client)[0]['id']==app.game_id


def test_board_result_and_export_roundtrip(client):
    for m in 'f3 e5 g4 Qh4#'.split():
        app.board.push_san(m)
        app.save()
    g=games(client)[0]
    assert g['result']=='0-1'
    path='/api/archive/'+g['id']
    pgn=client.get(path+'/pgn').text
    assert chess.pgn.read_game(io.StringIO(pgn)).end().board().fen()==app.board.fen()
    assert client.post('/api/archive/import',json={'text':pgn}).json()['duplicates']==1
    assert client.get(path).json()['positions'][-1]['san']=='Qh4#'


def test_multi_pgn_and_dedup(client):
    body={'text':'[White "Ada"]\n\n1.e4 (1.d4) e5 *\n\n[White "Ben"]\n\n1.Nf3 d5 *'}
    assert client.post('/api/archive/import',json=body).json()['added']==2
    assert client.post('/api/archive/import',json=body).json()['duplicates']==2
    assert client.get('/api/archive?q=ada&source=pgn').json()['total']==1
    assert not app.board.move_stack


def test_invalid_games(client):
    for text in ['not a game', '1. e5 *', '1. -- *','[Variant "Atomic"]\n\n1.e4 *']:
        assert client.post('/api/archive/import',json={'text':text}).status_code==400
    assert not games(client)


def test_online_policy_and_read_only(client):
    app.board.push_san('e4')
    app.save()
    path='/api/archive/'+app.game_id
    args={'revision':client.get(path).json()['revision'],'ply':0}
    app.mode='azure'
    assert client.get(path).json()['allowed'] is False
    assert client.get(path+'/evaluate',params=args).status_code==403
    app.mode='local'
    with patch('analysis_api.evaluate',return_value={'best':'Nf3'}):
        assert client.get(path+'/evaluate',params=args).json()['best']=='Nf3'
    assert app.history(app.board)==['e2e4']
    assert client.get(path+'/evaluate',params={**args,'revision':-1}).status_code==409
    assert client.get(path+'/evaluate',params={**args,'ply':10}).status_code==400


def test_lichess_sync_and_physical_priority(client,monkeypatch):
    monkeypatch.setenv('VISION_LICHESS_USER','example')
    g=dict(id='aA123456',status='resign',createdAt=1700000000000,moves='e4 e5',
           variant='standard',winner='white',players={'white':{'user':{'name':'Ada'}},'black':{}})
    with patch('game_archive.fetch_lichess',return_value=[g,dict(g,status='started')]):
        result=client.post('/api/archive/lichess').json()
        assert result['added']==result['skipped']==1
        assert client.post('/api/archive/lichess').json()['duplicates']==1
        app.mode='lichess'
        app.match={'game':g['id'],'color':'white','board':app.BOARD_ID}
        app.board.push_san('e4')
        app.board.push_san('e5')
        app.lichess_result='1-0'
        app.save()
        assert client.post('/api/archive/lichess').json()['duplicates']==1
    assert len(games(client))==1 and games(client)[0]['source']=='board'


def test_public_export_no_token_and_paging(client,monkeypatch):
    monkeypatch.setenv('VISION_LICHESS_USER','example')
    monkeypatch.setenv('VISION_LICHESS_TOKEN','secret')
    with patch('game_archive.requests.get') as fetch:
        response=fetch.return_value.__enter__.return_value
        response.status_code=200
        response.iter_lines.return_value=[b'{"status":"started","createdAt":900}']*archive.PAGE
        assert client.post('/api/archive/lichess?until=1000').json()['until']==899
        assert 'secret' not in str(fetch.call_args)
        assert fetch.call_args.kwargs['params']['until']==1000
