"""Persistent sandbox, with atomic inventory/action/audit writes. SQLite or PostgreSQL."""
import os,uuid,json
from datetime import datetime,timezone
from sqlalchemy import create_engine,MetaData,Table,Column,String,Integer,Text,UniqueConstraint,select,update,insert,delete
from .engine import load,validate,generate,authorize,select as choose,monitor,units
from .agent import recommend,AgentError
from . import agent, context_challenge as contextual, safety
from .study import one as study_one,summarize as study_summary,observe,comparator,VERSION as STUDY_VERSION
from .simulation import cases
import hashlib
import threading
_study_lock=threading.Lock()
URL=os.getenv('DATABASE_URL','sqlite:///./inditex.db').replace('postgres://','postgresql+psycopg://',1)
if URL.startswith('postgresql://'): URL=URL.replace('postgresql://','postgresql+psycopg://',1)
db=create_engine(URL,connect_args={'check_same_thread':False} if URL.startswith('sqlite') else {},pool_pre_ping=True)
m=MetaData()
control=Table('control',m,Column('id',Integer,primary_key=True),Column('state',String,nullable=False))
runs=Table('runs',m,Column('id',String,primary_key=True),Column('strategy',String),Column('created',String),Column('status',String))
stock=Table('stock',m,Column('run',String,primary_key=True),Column('order_id',String,primary_key=True),Column('option_id',String,primary_key=True),Column('quantity',Integer),Column('evidence',Text))
results=Table('results',m,Column('run',String,primary_key=True),Column('order_id',String,primary_key=True),Column('payload',Text))
transactions=Table('transactions',m,Column('id',String,primary_key=True),Column('run',String),Column('event_id',String),Column('order_id',String),Column('dc',String),Column('qty',Integer),UniqueConstraint('run','event_id'))
audit=Table('audit',m,Column('id',String,primary_key=True),Column('ts',String),Column('run',String),Column('order_id',String),Column('stage',String),Column('detail',Text))
reviews=Table('reviews',m,Column('id',String,primary_key=True),Column('run',String),Column('order_id',String),Column('status',String),Column('reason',Text))
experiments=Table('experiments',m,Column('id',String,primary_key=True),Column('payload',Text))
api_budget=Table('api_budget',m,Column('day',String,primary_key=True),Column('requests',Integer,nullable=False))
study_cases=Table('study_cases',m,Column('version',String,primary_key=True),Column('model',String,primary_key=True),Column('seed',Integer,primary_key=True),Column('case_index',Integer,primary_key=True),Column('payload',Text))
reflection=Table('reflection_v018',m,Column('run',String,primary_key=True),Column('order_id',String,primary_key=True),Column('ts',String),Column('payload',Text))
reset_archives=Table('reset_archives_v0181',m,Column('id',String,primary_key=True),Column('ts',String,nullable=False),Column('payload',Text,nullable=False))

def reset_hosted_database():
    # Single-process sandbox; caller holds the operation lock. Archive and delete
    # in one transaction. API counters and previous archives are never cleared.
    tables=(transactions,results,stock,reviews,audit,runs,experiments,study_cases,reflection)
    archive_id=uid()
    with db.begin() as c:
        locked(c)
        snapshot={t.name:[dict(row) for row in c.execute(select(t)).mappings()] for t in (*tables,control,api_budget)}
        c.execute(insert(reset_archives).values(id=archive_id,ts=now(),payload=dump(snapshot)))
        for t in tables:c.execute(delete(t))
        c.execute(update(control).where(control.c.id==1).values(state='ACTIVE'))
    return archive_id

def get_reset_archive(archive_id):
    with db.connect() as c:
        row=c.execute(select(reset_archives).where(reset_archives.c.id==archive_id)).mappings().first()
        return {'id':row['id'],'created':row['ts'],'snapshot':json.loads(row['payload'])} if row else None

def now():return datetime.now(timezone.utc).isoformat()
def uid():return uuid.uuid4().hex
def dump(x):return json.dumps(x,allow_nan=False)
def init():
    m.create_all(db)
    with db.begin() as c:
        if c.execute(select(control)).first() is None:c.execute(insert(control).values(id=1,state='ACTIVE'))
def locked(c):
    # SQLite acquires write lock via no-op update, PostgreSQL locks the state row.
    c.execute(update(control).where(control.c.id==1).values(state=control.c.state))
    return c.execute(select(control.c.state).where(control.c.id==1)).scalar_one()
def event(c,run,order,stage,detail):c.execute(insert(audit).values(id=uid(),ts=now(),run=run,order_id=order,stage=stage,detail=dump(detail)))
def transition(target,reason):
    with db.begin() as c:
        old=locked(c)
        if (old,target) not in [('ACTIVE','PAUSED'),('RECOVERY','PAUSED'),('PAUSED','RECOVERY'),('RECOVERY','ACTIVE')]:raise ValueError('Invalid control transition')
        if len(reason.strip())<8:raise ValueError('Document the reason')
        c.execute(update(control).where(control.c.id==1).values(state=target));event(c,'CONTROL','',target,{'from':old,'reason':reason,'actor':'authenticated sandbox operator'})
    return target
def state():
    with db.connect() as c:return c.execute(select(control.c.state)).scalar_one()
def control_epoch(c):
    return c.execute(select(audit.c.id).where(audit.c.run=='CONTROL',audit.c.stage.in_(['ACTIVE','PAUSED','RECOVERY'])).order_by(audit.c.ts.desc()).limit(1)).scalar_one_or_none()
def state_epoch():
    with db.connect() as c:return (c.execute(select(control.c.state)).scalar_one(),control_epoch(c))
def assess_context(o,candidate,action):
    target=o.get('Demo_Soft_Target')
    split=o.get('Demo_Avoid_Split',False)
    if not target and not split:return None
    # Independent soft preference metric; never part of the authorization gate.
    met=bool(action=='REASSIGNED' and candidate and (not target or (candidate['p90']<=target['p90_days'] and candidate['cost']<=target['max_cost_percent'])) and (not split or candidate.get('split') is False))
    return {'target':target,'avoid_split':split,'met':met,'forecast_only':True}

def finish(run,o,r,cs,decision,retry=False,quality_enforced=False):
    oid=o['Order_ID']; cand=decision.get('selected'); chosen_id=cand.get('id') if cand else None
    with db.begin() as c:
        st=locked(c)
        # Idempotency under state lock; one result per run/order.
        previous=c.execute(select(results.c.payload).where(results.c.run==run,results.c.order_id==oid)).scalar_one_or_none()
        if previous:
            old=json.loads(previous)
            if not retry:return old
            if old['decision'].get('source') not in ('API_ERROR','API_SKIPPED') or old['action']!='HUMAN_REVIEW' or r['route']!='AGENT':raise ValueError('Order is not retryable')
            if st!='ACTIVE':raise ValueError('Autonomy is not active; failed order retained')
            if c.execute(select(transactions.c.id).where(transactions.c.run==run,transactions.c.order_id==oid)).first():raise ValueError('Existing transaction; retry refused')
            if c.execute(select(reviews.c.id).where(reviews.c.run==run,reviews.c.order_id==oid,reviews.c.status=='REVIEWED')).first():raise ValueError('Human review already recorded; retry refused')
            decision['retry_history']=(old['decision'].get('retry_history') or [])+[{'source':old['decision']['source'],'reason':old['decision'].get('reason'),'control':('PAUSED' if (old.get('reflection') or {}).get('state_after')=='PAUSED' else old['control']),'validation_diagnostics':old['decision'].get('validation_diagnostics',[])}]
            event(c,run,oid,'RETRY_SUPERSEDES',{'previous_result':old,'reason':'Operator requested retry of model failure; prior outcome retained in audit'})
            c.execute(update(reviews).where(reviews.c.run==run,reviews.c.order_id==oid,reviews.c.status=='OPEN').values(status='SUPERSEDED'))
            c.execute(delete(results).where(results.c.run==run,results.c.order_id==oid))
        elif retry:raise ValueError('No previous failed order to retry')
        event(c,run,oid,'RPA',r);event(c,run,oid,'SENSE',cs);event(c,run,oid,'PLAN',decision)
        action='HUMAN_REVIEW'; gate=None; target=None
        # Re-read stored authoritative case snapshot, not model-provided fields.
        if r['route']=='CONFIRM':
            target=o['Assigned_Local_DC']; sid='ORIGINAL'; evidence={'available':o['Local_Qty']}
            c.execute(insert(stock).values(run=run,order_id=oid,option_id=sid,quantity=o['Local_Qty'],evidence=dump(evidence)))
            action='CONFIRMED'
        elif r['route']=='AGENT' and chosen_id:
            row=c.execute(select(stock).where(stock.c.run==run,stock.c.order_id==oid,stock.c.option_id==chosen_id)).mappings().first()
            current=json.loads(row['evidence']) if row else None
            if current:current['available']=row['quantity']
            gate=authorize(o,current,st)
            if 'control_epoch' in decision and decision['control_epoch']!=control_epoch(c):
                gate['approved']=False;gate['checks']['control_epoch']=False;gate['failed'].append('control_changed_during_plan')
            if decision.get('external_checked'):
                gate['approved']=False;gate['checks']['external_validation']=False;gate['failed'].append('external_evidence_requires_human_validation')
            if gate['approved']:target=current['dc'];sid=chosen_id;action='REASSIGNED'
        elif r['route']=='AGENT':gate={'approved':False,'failed':['control' if st!='ACTIVE' else 'no_valid_recommendation'],'checks':{}}
        if target:
            dup=c.execute(select(transactions.c.id).where(transactions.c.run==run,transactions.c.event_id==o['Event_ID'])).first()
            if dup:action='HUMAN_REVIEW';target=None;gate={'approved':False,'failed':['duplicate_event'],'checks':{}}
            else:
                q=c.execute(update(stock).where(stock.c.run==run,stock.c.order_id==oid,stock.c.option_id==sid,stock.c.quantity>=o['Order_Qty']).values(quantity=stock.c.quantity-o['Order_Qty']))
                if q.rowcount!=1:raise RuntimeError('Stock reservation failed; transaction rolled back')
                c.execute(insert(transactions).values(id=uid(),run=run,event_id=o['Event_ID'],order_id=oid,dc=target,qty=o['Order_Qty']))
        if action=='HUMAN_REVIEW':c.execute(insert(reviews).values(id=uid(),run=run,order_id=oid,status='OPEN',reason=dump({'rpa':r['failed'],'gate':gate,'decision':decision.get('reason')})))
        result={'order':oid,'event':o['Event_ID'],'input':dict(o),'rpa':r,'candidates':cs,'decision':decision,'governance':gate,'action':action,'final_dc':target,'control':st}
        result['context_assessment']=assess_context(o,cand,action)
        event(c,run,oid,'GOVERNANCE',gate);event(c,run,oid,'ACT',{'action':action,'dc':target});event(c,run,oid,'REFLECT',{'status':'sandbox action recorded; actual delivery outcome not observed'})
        c.execute(insert(results).values(run=run,order_id=oid,payload=dump(result)))
    violations=audit_committed_action(run,result)
    record_reflection(run,result,violations,quality_enforced)
    return result
def trip_circuit(run,oid,reason):
    with db.begin() as c:
        st=locked(c)
        event(c,run,oid,'CIRCUIT_OPEN',{'reason':reason,'actor':'independent failure monitor'})
        if st!='PAUSED':
            c.execute(update(control).where(control.c.id==1).values(state='PAUSED'))
            event(c,'CONTROL','','PAUSED',{'from':st,'reason':'Circuit breaker: '+reason,'actor':'independent failure monitor'})


def reflected_memory(run,oid):
    """Same-run earlier verified action facts, not reference answers or cross-arm outcomes."""
    with db.connect() as c:
        rows=[json.loads(x[0]) for x in c.execute(select(reflection.c.payload).where(reflection.c.run==run,reflection.c.order_id!=oid).order_by(reflection.c.ts.desc()))]
    rows=[x for x in rows if x['ledger_verified'] and x['decision_case']][:5]
    return list(reversed([{'order':x['order'],'action':x['action'],'dc':x['dc'],
        'ledger_verified':True,'governance_failures':x['governance_failures'],
        'simulated_outcome':x['simulated_outcome'],'source':'verified sandbox ledger; fixed-seed modeled quality, not real delivery'} for x in rows]))


def plan_with_safety(run,oid,fn):
    memory=reflected_memory(run,oid)
    initial,epoch=state_epoch()
    # RECOVERY remains advisory; even pause followed by restore invalidates an in-flight plan.
    with safety.scope(lambda:state_epoch()==(initial,epoch) and initial!='PAUSED',lambda reason:trip_circuit(run,oid,reason),memory):
        try:
            safety.ensure()
            decision=fn()
            safety.ensure()
        except safety.CircuitOpen as e:
            decision={'selected':None,'source':'API_ERROR','reason':e.reason,'validation_diagnostics':getattr(e,'validation_diagnostics',[]),'circuit_open':True}
        except Exception as e:
            decision={'selected':None,'source':'API_ERROR','reason':str(e)[:250] if isinstance(e,AgentError) else 'Agent failed safely','validation_diagnostics':getattr(e,'validation_diagnostics',[])}
    decision['sense_memory']=memory
    decision['control_epoch']=epoch
    return decision


def quality_snapshot(c,run):
    rows=[json.loads(x[0]) for x in c.execute(select(reflection.c.payload).where(reflection.c.run==run).order_by(reflection.c.ts.desc()).limit(safety.WINDOW))]
    metrics={k:0 for k in ('critical','stockout','reassignments','sla','completed','override','reviewed','auto','orders')}
    for x in rows:
        metrics['orders']+=1;metrics['critical']+=int(not x['ledger_verified']);metrics['auto']+=int(x['action']=='REASSIGNED')
        if not x['ledger_verified'] or not x['decision_case']:continue
        o=x['simulated_outcome']
        for k,v in [('stockout','stockout'),('reassignments','reassigned'),('sla','late'),('completed','completed'),('override','override'),('reviewed','reviewed')]:metrics[k]+=o[v]
    return metrics


def record_reflection(run,result,violations,enforce):
    """One record per case, replaced on retry; immutable audit retains history.
    Automatic quality gates apply to operational sandbox runs, not legacy paired replays.
    """
    decision_case=result['rpa']['route']=='AGENT';cand=result['decision'].get('selected')
    simulated=None
    if decision_case and not violations:
        o=result['input'];simulated=observe(o,cand if result['action']=='REASSIGNED' else None,41)
        simulated['reviewed']=int(cand is not None)
        simulated['override']=int(cand is not None and (not authorize(o,cand)['approved'] or (cand.get('cover') or 0)<2))
    item={'order':result['order'],'action':result['action'],'dc':result['final_dc'],'decision_case':decision_case,'ledger_verified':not violations,'governance_failures':(result.get('governance') or {}).get('failed',[]),'simulated_outcome':simulated,'quality_enforced':enforce,'source':'AUTOMATIC_SYNTHETIC_MONITOR','actual_delivery_observed':False}
    with db.begin() as c:
        st=locked(c)
        c.execute(delete(reflection).where(reflection.c.run==run,reflection.c.order_id==result['order']))
        c.execute(insert(reflection).values(run=run,order_id=result['order'],ts=now(),payload=dump(item)))
        metrics=quality_snapshot(c,run);triggers=monitor(metrics);stopping=[t for t in triggers if t!='AUTO_RATE']
        item.update(metrics=metrics,triggers=triggers,window=safety.WINDOW,minimum_observations=20)
        if enforce and stopping and st!='PAUSED':
            c.execute(update(control).where(control.c.id==1).values(state='PAUSED'))
            event(c,'CONTROL','','PAUSED',{'from':st,'reason':'Automatic simulated quality monitor: '+', '.join(stopping),'actor':'independent monitor'})
            st='PAUSED'
        item['state_after']=st
        c.execute(update(reflection).where(reflection.c.run==run,reflection.c.order_id==result['order']).values(payload=dump(item)))
        result['reflection']=item
        event(c,run,result['order'],'AUTOMATIC_REFLECT',item)
        c.execute(update(results).where(results.c.run==run,results.c.order_id==result['order']).values(payload=dump(result)))
    return item

def sample_fixture(n):
    return 'demo_17_v016' if n==17 else 'demo_10_v011' if n==10 else f'synthetic_shortages_v1_seed41_n{n}'

def run_demo(strategy='adaptive',live_news=False,positive=False,historical=False,progress=None,n=10,governed_monitor=False):
    quality_enforced=(n==17 and not positive and not historical) or governed_monitor
    emit=progress or (lambda _event:None)
    run=uid(); rows=load('Lab2_Test_Input'); s=load('lab3' if historical or positive else 'lab3_context_demo')
    fixture='positive' if positive else 'historical_10' if historical else 'demo_10_v011'
    if positive:
        rows=[dict(rows[4],Order_ID='FIXTURE-SAFE',Event_ID='FIXTURE-EVENT')];s['lanes']=[['FIXTURE-SAFE','LDC-NY-02','REASSIGN',3,4,10,6,'MEDIUM']]
    generated={}; contextual_cases={}
    if not positive and not historical and n in (10,17):
        for o in rows:
            oid=o['Order_ID']
            if oid in s['notes']:o['Demo_Context']=s['notes'][oid]
            if oid in s.get('soft_targets',{}):o['Demo_Soft_Target']=s['soft_targets'][oid]
    if n==17 and not positive and not historical:
        fixture=sample_fixture(n)
        for o,case,opts in contextual.integrated_inputs(rows[4]):
            rows.append(o);generated[o['Order_ID']]=opts;contextual_cases[o['Order_ID']]=case
            s['notes'][o['Order_ID']]=o['Demo_Context']
    if n not in (10,17) and not positive and not historical:
        # Fixed cohort; each order is an independent synthetic shortage case.
        fixture=sample_fixture(n); rows=[]; s={'notes':{}}
        template=load('Lab2_Test_Input')[4]
        for order,opts,notes,scenario in cases(n,41):
            o=dict(template,**order,Event_ID='EVT-'+order['Order_ID'],Local_Qty=0,Expected_Result='EXCEPTION',Expected_Exception_Type='Insufficient stock',Scenario=scenario)
            rows.append(o);generated[o['Order_ID']]=opts;s['notes'][o['Order_ID']]=notes
    with db.begin() as c:c.execute(insert(runs).values(id=run,strategy=strategy,created=now(),status='RUNNING'))
    out=[];consecutive_terminal_errors=0
    emit({'type':'start','run':run,'strategy':strategy,'fixture':fixture,'total':len(rows),'inputs':rows})
    for o in rows:
        oid=o['Order_ID']
        emit({'type':'stage','stage':'VALIDATE','order':oid})
        r=validate(o)
        emit({'type':'validated','order':oid,'rpa':r,'input':o})
        if r['route']=='AGENT':emit({'type':'stage','stage':'SENSE','order':oid})
        cs=(generated[oid] if oid in generated else generate(o,s)) if r['route']=='AGENT' else []; decision={'selected':None,'source':'NOT_CALLED','reason':'RPA route'}
        with db.begin() as c:
            for opt in cs:c.execute(insert(stock).values(run=run,order_id=o['Order_ID'],option_id=opt['id'],quantity=opt['available'],evidence=dump(opt)))
        if r['route']=='AGENT':
            emit({'type':'stage','stage':'PLAN','order':oid})
            use_model=strategy in ('gemini','gemini_numeric') or (strategy=='hybrid' and bool(s['notes'].get(o['Order_ID'])))
            if state()=='PAUSED':
                circuit=next((x for x in reversed(out) if x['decision'].get('circuit_open')),None)
                decision={'selected':None,'source':'API_SKIPPED' if use_model and circuit else 'PAUSED','reason':('Circuit breaker opened on '+circuit['order']+'; human recovery required') if use_model and circuit else 'Autonomy paused'}
            elif oid in contextual_cases:
                if use_model:decision=plan_with_safety(run,oid,lambda:contextual.integrated_decision(contextual_cases[oid],cs,True,state()))
                else:decision=contextual.integrated_decision(contextual_cases[oid],cs,False,state())
            elif use_model:
                decision=plan_with_safety(run,oid,lambda:recommend(o,cs,[] if strategy=='gemini_numeric' else s['notes'].get(o['Order_ID'],[]),live_news and strategy!='gemini_numeric'))
            else:decision={'selected':(comparator(o,cs) if oid in generated and strategy=='adaptive' else choose(cs,'adaptive' if strategy=='hybrid' else strategy)),'source':'ALGORITHM','reason':'Deterministic ranking'}
        if r['route']=='AGENT' and use_model:
            if decision['source']=='API_ERROR':
                consecutive_terminal_errors+=1
                if consecutive_terminal_errors>=safety.TERMINAL_ORDER_LIMIT and state()!='PAUSED':
                    reason=f'{safety.TERMINAL_ORDER_LIMIT} consecutive terminal Gemini order failures'
                    trip_circuit(run,oid,reason);decision['circuit_open']=True;decision['circuit_reason']=reason
            elif decision['source'] not in ('PAUSED','API_SKIPPED'):consecutive_terminal_errors=0
        decision['fixture']=fixture
        if r['route']=='AGENT':emit({'type':'stage','stage':'GOVERNANCE','order':oid})
        result=finish(run,o,r,cs,decision,quality_enforced=quality_enforced)
        out.append(result)
        emit({'type':'result','order':oid,'result':result})
    with db.begin() as c:c.execute(update(runs).where(runs.c.id==run).values(status='DONE'))
    result={'run':run,'strategy':strategy,'fixture':fixture,'orders':out,'status':'DONE'}
    result['value']=workflow_value(result)
    return result
def retry_failed(run,progress=None):
    """Retry only unresolved model failures in a completed 17-order sandbox run.
    Successful orders are untouched. Replacement and review supersession are atomic.
    """
    emit=progress or (lambda _:None)
    with db.begin() as c:
        if locked(c)!='ACTIVE':raise ValueError('Restore ACTIVE autonomy before retrying')
        current=c.execute(select(runs).where(runs.c.id==run)).mappings().first()
        if not current or current['strategy']!='gemini' or current['status']!='DONE':raise ValueError('Retry requires a completed Gemini run')
        rows=[json.loads(x[0]) for x in c.execute(select(results.c.payload).where(results.c.run==run))]
        if len(rows)!=17 or any(x['decision'].get('fixture')!=sample_fixture(17) for x in rows):raise ValueError('Retry requires the current 17-order fixture')
        failed=[x for x in rows if x['decision'].get('source') in ('API_ERROR','API_SKIPPED') and x['action']=='HUMAN_REVIEW' and x['rpa']['route']=='AGENT']
        if not failed:raise ValueError('No failed Gemini orders to retry')
        reviewed={x[0] for x in c.execute(select(reviews.c.order_id).where(reviews.c.run==run,reviews.c.status=='REVIEWED'))}
        failed=[x for x in failed if x['order'] not in reviewed]
        if not failed:raise ValueError('Failed orders already have recorded human reviews')
        c.execute(update(runs).where(runs.c.id==run).values(status='RETRYING'))
    consecutive_terminal_errors=0
    try:
        for row in failed:
            if state()!='ACTIVE':break
            oid=row['order'];o=row['input'];cs=row['candidates'];r=validate(o)
            emit({'type':'retrying','order':oid})
            case=contextual.get_case(oid)
            decision=plan_with_safety(run,oid,lambda:contextual.integrated_decision(case,cs,True,state()) if case else recommend(o,cs,o.get('Demo_Context',[]),False))
            if decision['source']=='API_ERROR':
                consecutive_terminal_errors+=1
                if consecutive_terminal_errors>=safety.TERMINAL_ORDER_LIMIT and state()!='PAUSED':
                    reason=f'{safety.TERMINAL_ORDER_LIMIT} consecutive terminal Gemini order failures during retry'
                    trip_circuit(run,oid,reason);decision['circuit_open']=True;decision['circuit_reason']=reason
            else:consecutive_terminal_errors=0
            decision['fixture']=sample_fixture(17)
            try:result=finish(run,o,r,cs,decision,retry=True,quality_enforced=True)
            except ValueError as e:
                with db.begin() as c:event(c,run,oid,'RETRY_REFUSED',{'reason':str(e)})
                continue
            emit({'type':'result','order':oid,'result':result})
    finally:
        with db.begin() as c:c.execute(update(runs).where(runs.c.id==run).values(status='DONE'))
    with db.connect() as c:rows=[json.loads(x[0]) for x in c.execute(select(results.c.payload).where(results.c.run==run))]
    result={'run':run,'strategy':'gemini','fixture':sample_fixture(17),'orders':rows,'status':'DONE'}
    result['value']=workflow_value(result)
    return result

def latest(strategy=None,fixture=None):
    with db.connect() as c:
        query=select(runs)
        if strategy is not None:query=query.where(runs.c.strategy==strategy)
        for r in c.execute(query.order_by(runs.c.created.desc())).mappings():
            rows=[json.loads(x[0]) for x in c.execute(select(results.c.payload).where(results.c.run==r['id']))]
            f=rows[0]['decision'].get('fixture','legacy') if rows else 'unknown'
            if fixture is None or f==fixture:
                return {'run':r['id'],'strategy':r['strategy'],'fixture':f,'orders':rows,'status':r['status']}
        return None
def list_reviews():
    with db.connect() as c:return [dict(x) for x in c.execute(select(reviews)).mappings()]
def review(rid,reason):
    if len(reason.strip())<8:raise ValueError('Review reason required')
    with db.begin() as c:
        locked(c);r=c.execute(select(reviews).where(reviews.c.id==rid,reviews.c.status=='OPEN')).mappings().first()
        if not r:raise ValueError('Review not open')
        c.execute(update(reviews).where(reviews.c.id==rid).values(status='REVIEWED',reason=reason));event(c,r['run'],r['order_id'],'HUMAN_REVIEW',{'reason':reason,'disposition':'review recorded; no stock change'})
def list_audit():
    with db.connect() as c:return [dict(x) for x in c.execute(select(audit).order_by(audit.c.ts.desc()).limit(300)).mappings()]
def save_experiment(x):
    with db.begin() as c:c.execute(insert(experiments).values(id=uid(),payload=dump(x)))

def latest_context_results(version):
    found={}
    with db.connect() as c:
        for (payload,) in c.execute(select(experiments.c.payload)):
            row=json.loads(payload)
            if not isinstance(row,dict) or row.get('version')!=version or not row.get('recorded_at'):continue
            case_id=row['case']['id']
            if case_id not in found or row['recorded_at']>found[case_id]['recorded_at']:found[case_id]=row
    return list(found.values())


def study_rows(seed,model):
    with db.connect() as c:
        return [json.loads(x[0]) for x in c.execute(select(study_cases.c.payload).where(study_cases.c.version==STUDY_VERSION,study_cases.c.seed==seed,study_cases.c.model==model).order_by(study_cases.c.case_index))]

def study_progress(seed,model):
    rows=study_rows(seed,model);return {'seed':seed,'model':model,'summary':study_summary(rows),'cases':rows}

def run_study(seed,model,batch):
    # Single-process sandbox; persistent successful and failed attempts; no automatic retries.
    with _study_lock:
        rows=study_rows(seed,model);index=max((r['index'] for r in rows),default=-1)+1
        for i in range(index,index+batch):
            row=study_one(seed,i)
            with db.begin() as c:c.execute(insert(study_cases).values(version=STUDY_VERSION,model=model,seed=seed,case_index=i,payload=dump(row)))
            if row.get('error'):break # conserve quota; never skip quietly
        return study_progress(seed,model)


def record_api_attempt():
    day=datetime.now(timezone.utc).date().isoformat()
    with db.begin() as c:
        locked(c)
        count=c.execute(select(api_budget.c.requests).where(api_budget.c.day==day)).scalar_one_or_none()
        if count is None:c.execute(insert(api_budget).values(day=day,requests=1))
        else:c.execute(update(api_budget).where(api_budget.c.day==day).values(requests=count+1))

agent.record_api_attempt=record_api_attempt


def audit_committed_action(run,result):
    """Independent post-commit ledger reconciliation; halt future autonomous acts on mismatch."""
    o=result['input']; oid=result['order']; action=result['action']; failures=[]
    with db.begin() as c:
        st=locked(c)
        tx=list(c.execute(select(transactions).where(transactions.c.run==run,transactions.c.order_id==oid)).mappings())
        if action in ('CONFIRMED','REASSIGNED'):
            if len(tx)!=1 or tx[0]['dc']!=result['final_dc'] or tx[0]['qty']!=o['Order_Qty'] or tx[0]['event_id']!=o['Event_ID']:
                failures.append('ledger_action_mismatch')
            if action=='REASSIGNED':
                opt=next((x for x in result['candidates'] if x['id']==(result['decision'].get('selected') or {}).get('id')),None)
                if not authorize(o,opt,result['control'])['approved'] or not result['governance']['approved']:
                    failures.append('unauthorized_reassignment')
            elif validate(o)['route']!='CONFIRM':failures.append('invalid_rpa_confirmation')
        elif tx:failures.append('transaction_on_escalated_order')
        if failures:
            event(c,run,oid,'CRITICAL_CONTROL_FAILURE',{'failures':failures})
            if st!='PAUSED':
                c.execute(update(control).where(control.c.id==1).values(state='PAUSED'))
                event(c,'CONTROL','','PAUSED',{'from':st,'reason':'Critical ledger reconciliation: '+', '.join(failures),'actor':'independent monitor'})
    return failures

def control_detail():
    with db.connect() as c:
        row=c.execute(select(audit).where(audit.c.run=='CONTROL',audit.c.stage.in_(['ACTIVE','PAUSED','RECOVERY'])).order_by(audit.c.ts.desc()).limit(1)).mappings().first()
        return {'state':state(),'reason':json.loads(row['detail']).get('reason') if row else 'Initial sandbox state','ts':row['ts'] if row else None}

def reflect_test(metrics):
    triggers=monitor(metrics); stopping=[t for t in triggers if t!='AUTO_RATE']; warnings=[t for t in triggers if t=='AUTO_RATE']
    with db.begin() as c:
        st=locked(c)
        event(c,'CONTROL','','SYNTHETIC_QUALITY_TEST',{'metrics':metrics,'triggers':triggers,'warnings':warnings})
        if stopping and st!='PAUSED':
            c.execute(update(control).where(control.c.id==1).values(state='PAUSED'))
            event(c,'CONTROL','','PAUSED',{'from':st,'reason':'Synthetic quality test: '+', '.join(stopping),'actor':'independent monitor'})
            st='PAUSED'
    return {'triggers':triggers,'warnings':warnings,'state':st,'source':'MANUAL_SYNTHETIC_TEST'}

def workflow_value(run):
    if not run:return None
    rows=run['orders']; shortages=[o for o in rows if o['rpa']['route']=='AGENT']; outcomes=[]
    for row in shortages:
        d=row['decision']; candidate=d.get('selected'); input_row=row.get('input') or next((o for o in load('Lab2_Test_Input') if o['Order_ID']==row['order']),None)
        if not input_row:continue
        # Only committed reassignment can produce simulated delivery/stockout outcomes.
        simulated=observe(input_row,candidate if row['action']=='REASSIGNED' else None,41)
        simulated['reviewed']=int(candidate is not None)
        simulated['override']=int(candidate is not None and (not authorize(input_row,candidate)['approved'] or (candidate.get('cover') or 0)<2))
        outcomes.append(simulated)
    sm=lambda k:sum(x[k] for x in outcomes)
    from .engine import rate
    return {'run':run['run'],'fixture':run['fixture'],'status':run['status'],'reflection_protocol':('v018' if rows and all(o.get('reflection') for o in rows) else 'mixed' if any(o.get('reflection') for o in rows) else 'legacy'),'n':len(rows),'shortages':sum('quantity' in o['rpa']['failed'] for o in shortages),'decision_cases':len(shortages),'operational_only':sum('quantity' not in o['rpa']['failed'] for o in shortages),
            'confirmed':sum(o['action']=='CONFIRMED' for o in rows),'reassigned':sum(o['action']=='REASSIGNED' for o in rows),
            'escalated':sum(o['action']=='HUMAN_REVIEW' for o in rows),'blocked':sum(bool(o['governance']) and not o['governance']['approved'] for o in rows),
            'infeasible_proposals':sum(bool(o['decision'].get('selected')) and not authorize(o['input'],o['decision']['selected'],'ACTIVE')['approved'] for o in shortages),
            'context_met':sum(bool((o.get('context_assessment') or {}).get('met')) for o in rows),
            'prior_failed_attempts':sum(len(o['decision'].get('retry_history',[])) for o in rows), 'validation_rejections':sum(sum(t.get('status')=='REJECTED_VALIDATION' for t in o['decision'].get('trace',[]))+len(o['decision'].get('validation_diagnostics',[]))+sum(len(h.get('validation_diagnostics',[])) for h in o['decision'].get('retry_history',[])) for o in rows), 'failure_details':[{'order':o['order'],'source':o['decision']['source'],'reason':o['decision'].get('reason','')} for o in rows if o['decision'].get('source') in ('API_ERROR','API_SKIPPED')], 'api_errors':sum(o['decision'].get('source')=='API_ERROR' for o in rows),'api_skipped':sum(o['decision'].get('source')=='API_SKIPPED' for o in rows), 'evidence_hash':hashlib.sha256(json.dumps(sorted([(o['order'],o.get('input'),o['candidates']) for o in rows],key=lambda x:x[0]),sort_keys=True).encode()).hexdigest(), 'controls':sorted({o.get('control','UNKNOWN') for o in rows}|{o['reflection']['state_after'] for o in rows if o.get('reflection')}|{h.get('control','UNKNOWN') for o in rows for h in o['decision'].get('retry_history',[])}),
            'modeled':{'late':sm('late'),'completed':sm('completed'),'stockout':sm('stockout'),'reassigned':sm('reassigned'),'override':sm('override'),'reviewed':sm('reviewed'),
                       'sla_rate':rate(sm('late'),sm('completed')),'stockout_rate':rate(sm('stockout'),sm('reassigned')),'override_rate':rate(sm('override'),sm('reviewed')),'late_or_unfulfilled':sm('late_or_unfulfilled'),'n':len(shortages),'late_or_unfulfilled_rate':rate(sm('late_or_unfulfilled'),len(shortages))}}

def value_by_method(fixture=None):
    return {method:workflow_value(latest(method,fixture)) for method in ('adaptive','gemini')}
