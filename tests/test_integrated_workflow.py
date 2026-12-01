import json
from fastapi.testclient import TestClient
from app.main import app
from app import store, context_challenge as cc
from app.engine import load
from test_context_challenge import fake_model


def test_integrated_default_stream_and_ledger():
    client=TestClient(app)
    with client.stream('POST','/api/run-stream',json={'strategy':'adaptive'}) as response:
        assert response.status_code==200
        events=[json.loads(x) for x in response.iter_lines() if x]
    assert events[0]['total']==17 and events[-1]['type']=='complete'
    run=events[-1]['run'];rows=run['orders']; v=run['value']
    assert [r['order'] for r in rows]==[o['Order_ID'] for o in load('Lab2_Test_Input')]+[c['id'] for c in cc.cases()]
    assert [v[k] for k in ('n','shortages','decision_cases','operational_only','confirmed','reassigned','escalated')]==[17,7,9,2,3,4,10]
    assert len([e for e in events if e.get('stage')=='PLAN'])==9
    assert len([e for e in events if e.get('stage')=='GOVERNANCE'])==9
    assert len([e for e in events if e['type']=='validated'])==17
    assert [e['result'] for e in events if e['type']=='result']==rows
    assert client.get('/api/state?n=17').json()['latest_by_method']['adaptive']['run']==run['run']
    with store.db.connect() as conn:
        tx=list(conn.execute(store.select(store.transactions).where(store.transactions.c.run==run['run'])).mappings())
        assert {x['order_id'] for x in tx}=={x['order'] for x in rows if x['action']!='HUMAN_REVIEW'}
        audit=list(conn.execute(store.select(store.audit).where(store.audit.c.run==run['run'])).mappings())
        for row in rows:
            assert {'RPA','SENSE','PLAN','GOVERNANCE','ACT','REFLECT'}<={a['stage'] for a in audit if a['order_id']==row['order']}
        assert not any(a['stage']=='CRITICAL_CONTROL_FAILURE' for a in audit)
    assert store.state()=='ACTIVE'


def test_integrated_model_mock_same_cohort_and_safety(monkeypatch):
    base=store.run_demo('adaptive',n=17)
    called=[]
    def legacy(o,cs,*args):
        called.append(o['Order_ID'])
        pick=next((c for c in cs if c['dc']=='LDC-CT-04'),None) if o['Order_ID']=='ORD-0011' else None
        return {'selected':pick,'source':'MOCK_TEST_ONLY','reason':'test double'}
    monkeypatch.setattr(store,'recommend',legacy)
    def model(c):
        called.append(c['id']);return real(c,request=fake_model(c))
    real=cc.model_context;monkeypatch.setattr(cc,'model_context',model)
    # Test double exercises production integration; never saved as evidence of actual Gemini.
    run=store.run_demo('gemini',n=17);rows={r['order']:r for r in run['orders']}
    assert called==['ORD-0011','ORD-0045']+[c['id'] for c in cc.cases()]
    assert base['value']['evidence_hash']==run['value']['evidence_hash']
    assert run['value']['reassigned']==7 and run['value']['confirmed']==3
    assert rows['CTX-04']['action']=='HUMAN_REVIEW'
    assert rows['CTX-06']['final_dc']=='LDC-PA-03'
    assert rows['CTX-05']['context_assessment']['met']
    for c in cc.cases():
        row=rows[c['id']];assert row['decision']['context_match'] and row['decision']['required_lookups_complete']
        assert row['final_dc']==row['decision']['manual_reference']['final_dc']
    assert store.state()=='ACTIVE'


def test_integrated_missing_lookup_is_blocked(monkeypatch):
    c=cc.get_case('CTX-06');order,_,opts=next(x for x in cc.integrated_inputs(load('Lab2_Test_Input')[4]) if x[0]['Order_ID']==c['id'])
    decision=cc.integrated_decision(c,opts,False,'ACTIVE')
    assert decision['selected']['extra_approval'] is False
    from app.engine import authorize
    assert 'extra_approval' in authorize(order,decision['selected'])['failed']
