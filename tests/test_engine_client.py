from server_python.engine_client import EngineClient


def test_request_response_and_stale_reply():
    sent=[];accepted=[]
    c=EngineClient("board", lambda *args: sent.append(args), accepted.append)
    request=c.request("some-fen", 150)
    assert sent and sent[0][1]["request_id"] == request
    c.receive({"event_type":"engine_response","request_id":"old","uci":"a2a4"})
    assert accepted == []
    c.receive({"event_type":"engine_response","request_id":request,"uci":"e2e4"})
    assert accepted == [{"event_type":"engine_response","request_id":request,"uci":"e2e4"}]
    assert not c.expire(request)


def test_offline_engine_expires():
    c=EngineClient("board", lambda *args: None, lambda *args: None)
    id=c.request("fen")
    assert c.expire(id)
    assert not c.expire(id)
