from fastapi.testclient import TestClient
from app import main,store
import pytest

@pytest.fixture
def hosted(monkeypatch,tmp_path):
    engine=store.create_engine('sqlite:///'+str(tmp_path/'hosted-test.db'),connect_args={'check_same_thread':False})
    monkeypatch.setattr(store,'db',engine)
    store.init()
    # Emulate PostgreSQL routing while exercising real SQLAlchemy transactions.
    monkeypatch.setattr(type(engine.url),'get_backend_name',lambda self:'postgresql')
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('DEMO_TOKEN','test-only-token')
    yield TestClient(main.app,headers={'X-Demo-Token':'test-only-token'})
    engine.dispose()

def test_hosted_reset_archive_and_counters(hosted):
    store.run_demo('adaptive',n=17)
    store.save_experiment({'test':True})
    store.transition('PAUSED','Test pause before reset')
    store.record_api_attempt()
    with store.db.connect() as c:before=list(c.execute(store.select(store.api_budget)))
    assert hosted.get('/api/state').json()['reset_available']
    response=hosted.post('/api/reset',json={'confirmation':'RESET'})
    assert response.status_code==200,response.text
    aid=response.json()['backup']
    snapshot=hosted.get('/api/reset-archive/'+aid).json()['snapshot']
    assert snapshot['runs'] and snapshot['reflection_v018'] and snapshot['control'][0]['state']=='PAUSED'
    with store.db.connect() as c:
        for t in (store.transactions,store.results,store.stock,store.reviews,store.audit,store.runs,store.experiments,store.study_cases,store.reflection):
            assert not list(c.execute(store.select(t)))
        assert list(c.execute(store.select(store.api_budget)))==before
    assert hosted.get('/api/state').json()['control']=='ACTIVE'
    assert hosted.post('/api/reset',json={'confirmation':'RESET'}).status_code==200
    assert hosted.get('/api/reset-archive/'+aid).status_code==200
    assert hosted.post('/api/run',json={'strategy':'adaptive','n':17}).status_code==200

def test_hosted_reset_requires_token_confirmation_and_idle(hosted,monkeypatch):
    assert TestClient(main.app).post('/api/reset',json={'confirmation':'RESET'}).status_code==401
    assert hosted.post('/api/reset',json={'confirmation':'NO'}).status_code==422
    with main.mutation():assert hosted.post('/api/reset',json={'confirmation':'RESET'}).status_code==409
    monkeypatch.delenv('DEMO_TOKEN')
    assert not main.reset_available()
    assert hosted.post('/api/reset',json={'confirmation':'RESET'}).status_code==401

def test_hosted_reset_rolls_back_if_delete_fails(hosted):
    from sqlalchemy import event
    store.run_demo('adaptive',n=17)
    def fail(conn,cursor,statement,parameters,context,executemany):
        if statement.startswith('DELETE FROM results'):raise RuntimeError('simulated failure')
    event.listen(store.db,'before_cursor_execute',fail)
    try:assert hosted.post('/api/reset',json={'confirmation':'RESET'}).status_code==500
    finally:event.remove(store.db,'before_cursor_execute',fail)
    with store.db.connect() as c:
        assert list(c.execute(store.select(store.transactions)))
        assert list(c.execute(store.select(store.results)))
        assert not list(c.execute(store.select(store.reset_archives)))
