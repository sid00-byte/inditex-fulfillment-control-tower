import json
import pytest
from fastapi.testclient import TestClient
from app import store, context_challenge as cc, agent
from app.main import app
from app.engine import load,generate
from test_context_challenge import response,fake_model

def test_context_repairs_invalid_evidence_and_fields():
    c=cc.get_case('CTX-07');calls=[]
    def request(contents,tools):
        calls.append(1)
        if len(calls)==1:return response(('submit_context',{'avoid_split':'false','deadline_days':4,'evidence_ids':['LDC-CT-04'],'reason':'invalid'}))
        feedback=contents[-1]['parts'][0]['functionResponse']['response']
        assert not feedback['accepted'] and any('R7-1' in s for s in feedback['errors'])
        return response(('submit_context',{'avoid_split':False,'deadline_days':4,'max_cost_percent':20,'evidence_ids':['R7-1'],'reason':'test correction'}))
    context,keys,trace,reason,ids=cc.model_context(c,request)
    assert len(calls)==2 and ids==['R7-1'] and context['deadline']==4
    assert trace[0]['status']=='REJECTED_VALIDATION' and trace[-1]['args']['evidence_ids']==ids
    assert 'LDC-CT-04' not in json.dumps(trace[0])

def test_original_agent_repairs_invalid_recommendation():
    o=load('Lab2_Test_Input')[4];cs=generate(o)
    replies=iter([response(('submit',{'option_id':'fake','reason':'wrong'})),response(('submit',{'option_id':'ESCALATE','reason':'test correction'}))])
    d=agent.recommend(o,cs,request=lambda *_:next(replies))
    assert d['selected'] is None and d['trace'][0]['status']=='REJECTED_VALIDATION'

def prepare(monkeypatch):
    real=cc.model_context;calls=[]
    def model(c):
        calls.append(c['id'])
        if c['id']=='CTX-07' and calls.count('CTX-07')==1:raise agent.AgentError('Malformed context or unsupported evidence ID')
        return real(c,request=fake_model(c))
    monkeypatch.setattr(cc,'model_context',model)
    monkeypatch.setattr(store,'recommend',lambda o,cs,*args:{'selected':None,'source':'MOCK_TEST_ONLY','reason':'test abstention'})
    return store.run_demo('gemini',n=17),calls

def test_retry_preserves_other_orders_ledger_and_evidence(monkeypatch):
    first,calls=prepare(monkeypatch);rid=first['run'];old={r['order']:r for r in first['orders']}
    assert first['value']['api_errors']==1
    client=TestClient(app)
    events=[json.loads(l) for l in client.post('/api/retry-failed/'+rid,json={}).text.splitlines()]
    assert events[-1]['type']=='complete';new=events[-1]['run'];rows={r['order']:r for r in new['orders']}
    assert calls[-1]=='CTX-07' and calls.count('CTX-07')==2 and len(calls)==8
    assert all(rows[k]==v for k,v in old.items() if k!='CTX-07')
    assert rows['CTX-07']['action']=='REASSIGNED' and rows['CTX-07']['final_dc']=='LDC-CT-04'
    assert new['value']['evidence_hash']==first['value']['evidence_hash'] and new['value']['api_errors']==0
    assert new['value']['prior_failed_attempts']==1
    with store.db.connect() as c:
        assert len(list(c.execute(store.select(store.transactions).where(store.transactions.c.run==rid,store.transactions.c.order_id=='CTX-07'))))==1
        assert c.execute(store.select(store.reviews.c.status).where(store.reviews.c.run==rid,store.reviews.c.order_id=='CTX-07')).scalar_one()=='SUPERSEDED'
        assert c.execute(store.select(store.audit.c.stage).where(store.audit.c.run==rid,store.audit.c.stage=='RETRY_SUPERSEDES')).scalar_one()=='RETRY_SUPERSEDES'
    with pytest.raises(ValueError,match='No failed'):store.retry_failed(rid)

def test_retry_respects_pause_and_review(monkeypatch):
    first,_=prepare(monkeypatch);rid=first['run']
    store.transition('PAUSED','test pause before retry')
    try:
        with pytest.raises(ValueError,match='ACTIVE'):store.retry_failed(rid)
    finally:
        store.transition('RECOVERY','test recovery');store.transition('ACTIVE','test restored state')
    with store.db.connect() as c:review=c.execute(store.select(store.reviews.c.id).where(store.reviews.c.run==rid,store.reviews.c.order_id=='CTX-07')).scalar_one()
    store.review(review,'test documented human review')
    with pytest.raises(ValueError,match='human reviews'):store.retry_failed(rid)
