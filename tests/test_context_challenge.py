import pytest
from app import context_challenge as cc
from app.agent import AgentError


def response(*calls):
    return {'candidates':[{'content':{'role':'model','parts':[{'functionCall':{'name':name,'args':args}} for name,args in calls]}}]}


def fake_model(c):
    """Scripted test double, never reported as a real Gemini result."""
    manual=c['manual'];ids=[r['id'] for r in c['reports']]+manual['lookups']
    args={'avoid_split':manual['avoid_split'],'evidence_ids':ids,'reason':'Synthetic test double; no real model inference.'}
    if manual['deadline'] is not None:args.update(deadline_days=manual['deadline'],max_cost_percent=manual['max_cost'])
    answers=[]
    if manual['lookups']:answers.append(response(*[('lookup',{'system':k}) for k in manual['lookups']]))
    answers.append(response(('submit_context',args)))
    it=iter(answers)
    return lambda *_:next(it)

@pytest.mark.parametrize('case_id,baseline,reference',[
 ('CTX-01','LDC-NY-02','LDC-CT-04'),('CTX-02',None,'LDC-CT-04'),('CTX-03',None,'LDC-CT-04'),('CTX-04',None,None),('CTX-05','LDC-NY-02','LDC-CT-04'),('CTX-06',None,'LDC-PA-03'),('CTX-07','LDC-CT-04','LDC-CT-04')])
def test_seeded_controls(case_id,baseline,reference):
    c=cc.get_case(case_id);r=cc.evaluate(c)
    assert r['baseline']['final_dc']==baseline and r['control']['final_dc']==reference and r['gemini'] is None
    assert r['synthetic'] and r['execution'].startswith('READ_ONLY')
    assert 'manual' not in r['case'] and 'records' not in r['case']

@pytest.mark.parametrize('case_id',[f'CTX-{i:02}' for i in range(1,8)])
def test_tool_workflow_with_test_double(case_id):
    c=cc.get_case(case_id);r=cc.evaluate(c,True,request=fake_model(c));g=r['gemini']
    assert g['source']=='TEST_DOUBLE' and g['context_match'] and g['required_lookups_complete'] and g['decision_match']
    assert g['trace'][-1]['tool']=='submit_context'
    assert g['citation_ids_valid']

@pytest.mark.parametrize('case_id,gate_check',[('CTX-02','capacity'),('CTX-03','sla_p90'),('CTX-04','stock'),('CTX-06','extra_approval')])
def test_missing_lookup_cannot_bypass_gate(case_id,gate_check):
    c=cc.get_case(case_id);r=cc.solve(c,cc.plan_context(),set())
    assert r['action']=='HUMAN_REVIEW' and gate_check in r['gate']['failed']

@pytest.mark.parametrize('bad',[{'deadline_days':4},{'deadline_days':True,'max_cost_percent':20},{'deadline_days':4,'max_cost_percent':-1},{'avoid_split':'yes'},{'evidence_ids':['invented']},{'selected':'REASSIGN:LDC-CT-04'}])
def test_reject_malformed_or_unauthorized_context(bad):
    c=cc.get_case('CTX-01');args={'avoid_split':False,'evidence_ids':['R1-1'],'reason':'test'};args.update(bad)
    replies=iter([response(('submit_context',args))])
    def request(contents,tools):
        try:return next(replies)
        except StopIteration:
            assert contents[-1]['parts'][0]['functionResponse']['response']['accepted'] is False
            raise AgentError('test provider stopped')
    with pytest.raises(AgentError):cc.model_context(c,request)

def test_model_no_oracle_leak_and_unavailable():
    c=cc.get_case('CTX-02')
    def inspect(contents,tools):
        import json
        payload=json.loads(contents[0]['parts'][0]['text'])
        assert set(payload)=={'task','order','reports','erp_candidates'}
        assert '96%' not in json.dumps(payload)
        raise AgentError('synthetic outage')
    r=cc.evaluate(c,True,request=inspect)
    assert r['gemini']['source']=='API_ERROR' and r['gemini']['action']=='HUMAN_REVIEW'


def test_pause_and_unknown_tools():
    c=cc.get_case('CTX-06');r=cc.evaluate(c,True,state='PAUSED',request=fake_model(c))
    assert all(r[k]['action']=='HUMAN_REVIEW' for k in ('baseline','control','gemini'))
    with pytest.raises(AgentError):cc.model_context(c,lambda *_:response(('lookup',{'system':'write_stock'})))


def test_api_integration(monkeypatch):
    from app.main import app
    from app import store
    from fastapi.testclient import TestClient
    monkeypatch.delenv('GEMINI_FREE_TIER_CONFIRMED',raising=False)
    client=TestClient(app)
    assert len(client.get('/api/context-challenge').json()['cases'])==7
    with store.db.connect() as conn: before=len(list(conn.execute(store.select(store.transactions))))
    result=client.post('/api/context-challenge',json={'case_id':'CTX-06'});assert result.status_code==200
    assert result.json()['control']['final_dc']=='LDC-PA-03'
    with store.db.connect() as conn: after=len(list(conn.execute(store.select(store.transactions))))
    assert before==after
    assert client.post('/api/context-challenge',json={'case_id':'missing'}).status_code==404
    assert client.post('/api/context-challenge',json={'case_id':'CTX-01','live':True}).status_code==400
    assert 'Run 17 orders' in client.get('/').text
    assert 'contextPanel' not in client.get('/').text and 'Why use Gemini at all?' not in client.get('/').text
