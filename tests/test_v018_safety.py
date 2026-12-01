import io,json
import pytest
from fastapi.testclient import TestClient
from app import agent,store,safety,context_challenge as cc
from app.engine import load,generate
from app.main import app
from app.study import comparator


def response(name,args):
    return {'candidates':[{'content':{'role':'model','parts':[{'functionCall':{'name':name,'args':args}}]}}]}

@pytest.fixture
def active():
    def restore():
        if store.state()=='PAUSED':store.transition('RECOVERY','Test recovery verification')
        if store.state()=='RECOVERY':store.transition('ACTIVE','Test operator authorization')
    restore()
    yield
    restore()


def test_repeated_invalid_submissions_pause_and_skip(active,monkeypatch):
    calls=[]
    def model(o,cs,*args):
        def request(*_):
            calls.append(1);return response('submit',{'option_id':'unsupported','reason':'invalid'})
        return agent.recommend(o,cs,request=request)
    monkeypatch.setattr(store,'recommend',model)
    run=store.run_demo('gemini',n=17);v=run['value'];rows={r['order']:r for r in run['orders']}
    assert len(calls)==safety.VALIDATION_LIMIT
    assert rows['ORD-0011']['decision']['circuit_open'] and rows['ORD-0011']['decision']['source']=='API_ERROR'
    assert len(rows['ORD-0011']['decision']['validation_diagnostics'])==safety.VALIDATION_LIMIT
    assert v['api_errors']==1 and v['api_skipped']==8 and v['confirmed']==3 and v['reassigned']==0
    assert store.state()=='PAUSED' and 'invalid Gemini submissions' in store.control_detail()['reason']
    with store.db.connect() as c:
        assert c.execute(store.select(store.audit.c.stage).where(store.audit.c.run==run['run'],store.audit.c.stage=='CIRCUIT_OPEN')).scalar_one()=='CIRCUIT_OPEN'


def test_context_stalled_tools_trip_circuit():
    c=cc.get_case('CTX-01');trips=[];calls=[]
    def request(*_):
        calls.append(1);return response('lookup',{'system':'warehouse'})
    with safety.scope(lambda:True,trips.append,[]):
        with pytest.raises(safety.CircuitOpen,match='without new tool evidence'):cc.model_context(c,request)
    assert len(calls)==1+safety.STALL_LIMIT and len(trips)==1


def test_correction_still_works_with_scope():
    c=cc.get_case('CTX-07');trips=[]
    answers=iter([response('submit_context',{'avoid_split':'false','evidence_ids':['fake'],'reason':'invalid'}),response('submit_context',{'avoid_split':False,'evidence_ids':['R7-1'],'reason':'corrected'})])
    with safety.scope(lambda:True,trips.append,[]):
        _,_,trace,_,ids=cc.model_context(c,lambda *_:next(answers))
    assert ids==['R7-1'] and trace[0]['status']=='REJECTED_VALIDATION' and not trips


def test_transport_circuit_without_socket_timeout(monkeypatch):
    monkeypatch.setenv('GEMINI_FREE_TIER_CONFIRMED','yes');monkeypatch.setenv('GEMINI_API_KEY','test');monkeypatch.setenv('GEMINI_MODEL','test')
    monkeypatch.setattr(agent,'record_api_attempt',None);monkeypatch.setattr(agent.time,'sleep',lambda _:None)
    calls=[];trips=[]
    def request(req,timeout):
        calls.append(timeout);raise TimeoutError('test')
    monkeypatch.setattr(agent.urllib.request,'urlopen',request)
    with safety.scope(lambda:True,trips.append,[]):
        with pytest.raises(safety.CircuitOpen,match='transport failures'):agent.call_api([],[])
    assert calls==[None]*safety.TRANSPORT_LIMIT and len(trips)==1


def test_transport_recovers_without_total_attempt_cap(monkeypatch):
    monkeypatch.setenv('GEMINI_FREE_TIER_CONFIRMED','yes');monkeypatch.setenv('GEMINI_API_KEY','test');monkeypatch.setenv('GEMINI_MODEL','test')
    monkeypatch.setattr(agent,'record_api_attempt',None);monkeypatch.setattr(agent.time,'sleep',lambda _:None)
    calls=[];trips=[]
    def request(req,timeout):
        assert timeout is None;calls.append(1)
        if len(calls)%13:raise TimeoutError('test')
        return io.BytesIO(b'{"candidates":[]}')
    monkeypatch.setattr(agent.urllib.request,'urlopen',request)
    with safety.scope(lambda:True,trips.append,[]):
        for _ in range(3):agent.call_api([],[])
    assert len(calls)==39 and not trips


def test_feedback_flows_into_both_model_paths(active,monkeypatch):
    prompts={}
    def request(contents,tools):
        p=json.loads(contents[0]['parts'][0]['text']);oid=p.get('order',{}).get('Order_ID') or ('ORD-0011' if p['quantity']==1 else 'ORD-0045');prompts[oid]=p
        if 'order' in p:
            return response('submit_context',{'avoid_split':False,'evidence_ids':[p['reports'][0]['id']],'reason':'test only'})
        return response('submit',{'option_id':'ESCALATE','reason':'test only'})
    orig=agent.recommend;ctx=cc.model_context
    monkeypatch.setattr(store,'recommend',lambda o,cs,*args:orig(o,cs,*args,request=request))
    monkeypatch.setattr(cc,'model_context',lambda c:ctx(c,request))
    before=store.run_demo('adaptive',n=17);after=store.run_demo('gemini',n=17)
    assert 'prior_verified_sandbox_feedback' not in prompts['ORD-0011']
    assert [x['order'] for x in prompts['ORD-0045']['prior_verified_sandbox_feedback']]==['ORD-0011']
    assert prompts['CTX-01']['prior_verified_sandbox_feedback'][-1]['order']=='ORD-0045'
    assert 'not real delivery' in prompts['CTX-01']['prior_verified_sandbox_feedback'][0]['source']
    assert 'manual' not in prompts['CTX-01']
    assert before['value']['evidence_hash']==after['value']['evidence_hash']
    assert all(r['reflection']['ledger_verified'] for r in after['orders'])
    assert after['orders'][-1]['reflection']['metrics']['orders']==17


def test_automatic_quality_pause_on_larger_governed_sample(active):
    run=TestClient(app).post('/api/run',json={'strategy':'adaptive','n':50,'governed_monitor':True}).json()
    rows=run['orders'];first=next(i for i,x in enumerate(rows) if x['reflection']['state_after']=='PAUSED')
    item=rows[first]['reflection'];assert item['metrics']['reassignments']>=20
    assert 'STOCKOUT_RATE' in item['triggers'] and store.state()=='PAUSED'
    assert all(x['action']!='REASSIGNED' for x in rows[first+1:])
    assert 'PAUSED' in run['value']['controls']


def test_repeat_demo_does_not_inflate_sample(active):
    a=store.run_demo(n=17);b=store.run_demo(n=17)
    for run in [a,b]:
        r=run['orders'][-1]['reflection'];assert r['quality_enforced'] and r['metrics']['orders']==17 and not r['triggers']
    assert store.state()=='ACTIVE'


def test_pause_resume_invalidates_inflight_plan(active,monkeypatch):
    def model(o,cs,*args):
        if o['Order_ID']=='ORD-0011':
            store.transition('PAUSED','Test mid-plan suspension');store.transition('RECOVERY','Test corrected condition');store.transition('ACTIVE','Test documented restoration')
        return {'selected':comparator(o,cs),'source':'MOCK_TEST_ONLY'}
    monkeypatch.setattr(store,'recommend',model)
    run=store.run_demo('gemini',n=10);x=next(x for x in run['orders'] if x['order']=='ORD-0011')
    assert x['action']=='HUMAN_REVIEW' and x['decision']['source']=='API_ERROR'
    assert 'stopped at next safe boundary' in x['decision']['reason']


def test_reflection_retry_replaces_record_not_denominator(active,monkeypatch):
    from test_validation_recovery import prepare
    run,_=prepare(monkeypatch);rid=run['run'];after=store.retry_failed(rid)
    with store.db.connect() as c:
        rows=list(c.execute(store.select(store.reflection.c.payload).where(store.reflection.c.run==rid)))
        assert len(rows)==17
        item=next(json.loads(x[0]) for x in rows if json.loads(x[0])['order']=='CTX-07')
        assert item['metrics']['orders']==17 and item['action']=='REASSIGNED'
    assert after['value']['api_errors']==0


def test_consecutive_terminal_orders_trip_circuit(active,monkeypatch):
    calls=[]
    def fail(*args):
        calls.append(1);raise agent.AgentError('test permanent provider error')
    monkeypatch.setattr(store,'recommend',fail);monkeypatch.setattr(cc,'model_context',fail)
    run=store.run_demo('gemini',n=17)
    assert len(calls)==3 and run['value']['api_errors']==3 and run['value']['api_skipped']==6
    assert 'consecutive terminal' in store.control_detail()['reason']
    assert store.state()=='PAUSED'
