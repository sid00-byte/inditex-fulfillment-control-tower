import io, json, urllib.error
import pytest
from app import agent, store, context_challenge as cc
from app.engine import generate, load

@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('GEMINI_FREE_TIER_CONFIRMED','yes')
    monkeypatch.setenv('GEMINI_API_KEY','test-only')
    monkeypatch.setenv('GEMINI_MODEL','test-model')
    monkeypatch.setenv('GEMINI_TIMEOUT_SECONDS','25') # ignored legacy value
    monkeypatch.setattr(agent,'record_api_attempt',None)
    monkeypatch.setattr(agent.time,'sleep',lambda _:None)

def test_no_socket_timeout_or_output_cap(monkeypatch,configured):
    def check(req,timeout):
        assert timeout is None
        assert 'maxOutputTokens' not in json.loads(req.data)['generationConfig']
        return io.BytesIO(b'{"candidates":[]}')
    monkeypatch.setattr(agent.urllib.request,'urlopen',check)
    assert agent.call_api([],[])=={'candidates':[]}

@pytest.mark.parametrize('failure',[TimeoutError('socket'),urllib.error.URLError(TimeoutError('socket')),503,504,429])
def test_retry_until_success(monkeypatch,configured,failure):
    calls=[]; delays=[]
    def flaky(req,timeout):
        calls.append(timeout)
        if len(calls)<=12:
            if isinstance(failure,int):raise urllib.error.HTTPError('https://example.invalid',failure,'test',{'Retry-After':'75'},None)
            raise failure
        return io.BytesIO(b'{"candidates":[]}')
    monkeypatch.setattr(agent.urllib.request,'urlopen',flaky)
    monkeypatch.setattr(agent.time,'sleep',delays.append)
    assert agent.call_api([],[])=={'candidates':[]}
    assert calls==[None]*13 and len(delays)==12
    assert all(d>=75 for d in delays) if isinstance(failure,int) else max(delays)==60

@pytest.mark.parametrize('code',[400,401,403,404])
def test_permanent_http_error(monkeypatch,configured,code):
    def fail(*args,**kwargs):raise urllib.error.HTTPError('https://example.invalid',code,'test',{},None)
    monkeypatch.setattr(agent.urllib.request,'urlopen',fail)
    with pytest.raises(agent.AgentError,match=str(code)):agent.call_api([],[])

def test_permanent_error_does_not_skip_next_order(monkeypatch):
    called=[]
    def model(o,cs,*args):
        called.append(o['Order_ID'])
        if len(called)==1:raise agent.AgentError('simulated failure')
        return {'selected':None,'source':'MOCK_TEST_ONLY','reason':'test abstention'}
    monkeypatch.setattr(store,'recommend',model)
    run=store.run_demo('gemini',n=10)
    assert called==['ORD-0011','ORD-0045']
    assert run['value']['api_errors']==1 and run['value']['api_skipped']==0
    assert all(o['action']=='HUMAN_REVIEW' for o in run['orders'] if o['rpa']['route']=='AGENT')

def response(*calls):
    return {'candidates':[{'content':{'role':'model','parts':[{'functionCall':{'name':name,'args':args}} for name,args in calls]}}]}

def test_original_agent_unlimited_turns_and_calls():
    o=load('Lab2_Test_Input')[4];cs=generate(o)
    answers=iter([response(*[('inventory',{})]*7)]*10+[response(('submit',{'option_id':'ESCALATE','reason':'test'}))])
    result=agent.recommend(o,cs,request=lambda *_:next(answers))
    assert len(result['trace'])==71 and result['selected'] is None

def test_context_agent_unlimited_turns_and_calls():
    c=cc.get_case('CTX-01')
    answers=iter([response(*[('lookup',{'system':'warehouse'})]*7)]*10+[response(('submit_context',{'avoid_split':False,'evidence_ids':['R1-1'],'reason':'test'}))])
    _,keys,trace,_,_=cc.model_context(c,request=lambda *_:next(answers))
    assert len(trace)==71 and keys=={'warehouse'}
