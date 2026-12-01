"""Paired synthetic independent cases; no production claims, no fabricated model decisions."""
import random,hashlib,math,time
from .engine import select,authorize,rate,score
from .agent import recommend,AgentError

def rng(*parts):return random.Random(int(hashlib.sha256('|'.join(map(str,parts)).encode()).hexdigest()[:16],16))
def cases(n,seed):
    for i in range(n):
        r=rng(seed,i);scenario=r.choice(['routine','demand_surge','carrier_disruption','combined']);o={'Order_ID':f'SIM-{i:05}','Order_Qty':r.randint(1,3),'SKU':'SKU-1003','Assigned_Local_DC':'LDC-PA-03'};cs=[];notes=[]
        for dc in ['LDC-NY-02','LDC-CT-04','LDC-NJ-01']:
            demand=r.uniform(1,5);available=r.randint(2,22);expected=r.uniform(2.2,4.6);p90=expected+r.uniform(.3,1.0);disruption=int(scenario in ('carrier_disruption','combined') and r.random()<.25);surge=scenario in ('demand_surge','combined');actual_demand=demand*(1.7 if surge else 1);notes.append(f'{dc}: '+('official lane disruption flag; requires revalidation. ' if disruption else 'no verified lane disruption. ')+('regional promotion expected; demand estimate adjusted.' if surge else 'normal demand.'))
            cs.append({'id':'REASSIGN:'+dc,'dc':dc,'mode':'REASSIGN','sku':o['SKU'],'available':available,'after':available-o['Order_Qty'],'age':r.choice([5,10,20,45]),'status':'Fulfillable','capacity':round(r.uniform(45,96),2),'expected':round(expected,2),'p90':round(p90,2),'cost':round(r.uniform(3,25),2),'cover':max(0,available-o['Order_Qty'])/actual_demand,'demand':actual_demand,'eta':None,'disruption':disruption})
        yield o,cs,notes,scenario

def experiment(n=120,seed=41,include_live=False,live_limit=10):
    # All scenarios are shortage cases, independent copies; same random draws per order/DC.
    cohort=list(cases(n,seed)); strategies=['priority','weighted','adaptive'];
    if include_live:strategies+=['gemini_numeric','gemini','hybrid']
    results=[]; traces=[]
    for strategy in strategies:
        # identical subset for all if live enabled; global call cap, not claimed large-scale live study
        subset=cohort[:min(n,live_limit)] if include_live else cohort
        m=dict(orders=len(subset),completed=0,reassignments=0,sla=0,stockout=0,reviewed=0,override=0,unfulfilled=0,blocked=0,auto=0,api_errors=0,model_cases=0,cost=0.0,critical=0);start=time.monotonic()
        for o,cs,notes,scenario in subset:
            model=strategy in ('gemini_numeric','gemini') or (strategy=='hybrid' and scenario!='routine');error=False
            if model:
                m['model_cases']+=1
                try:c=recommend(o,cs,[] if strategy=='gemini_numeric' else notes)['selected']
                except Exception:c=None;error=True;m['api_errors']+=1
            else:c=select(cs,'adaptive' if strategy=='hybrid' else strategy)
            gate=authorize(o,c); eligible=[x for x in cs if authorize(o,x)['approved']];human=min(eligible,key=lambda x:(score(x,True),x['id'])) if eligible else None
            # Independent simulated reviewer examines every initial proposal, even auto-approved ones, in shadow mode.
            if c is not None:m['reviewed']+=1;m['override']+=int(human is None or c['id']!=human['id'])
            if not gate['approved']:m['blocked']+=1;m['unfulfilled']+=1
            else:
                m['auto']+=1;m['reassignments']+=1;r=rng(seed,o['Order_ID'],c['dc'],'outcome');d=max(0,c['expected']+r.gauss(0,max(.15,(c['p90']-c['expected'])/1.28155))); demand=max(0,r.gauss(c['demand']*2,c['demand']*.65));stockout=demand>c['after'];m['stockout']+=int(stockout);m['cost']+=c['cost'];m['completed']+=int(not stockout);m['sla']+=int(not stockout and d>5);m['unfulfilled']+=int(stockout)
            if len(traces)<40:traces.append({'strategy':strategy,'order':o['Order_ID'],'scenario':scenario,'choice':c['id'] if c else None,'approved':gate['approved'],'api_error':error})
        m['sla_rate']=rate(m['sla'],m['completed']);m['stockout_rate']=rate(m['stockout'],m['reassignments']);m['override_rate']=rate(m['override'],m['reviewed']);m['unfulfilled_rate']=rate(m['unfulfilled'],m['orders']);m['late_or_unfulfilled_rate']=rate(m['sla']+m['unfulfilled'],m['orders']);m['seconds']=round(time.monotonic()-start,3);m['strategy']=strategy;m['mean_extra_cost_pct']=rate(m['cost'],m['reassignments']);results.append(m)
    return {'seed':seed,'mode':'LIVE_MODEL_SYNTHETIC_OUTCOMES' if include_live else 'ALGORITHMIC_ONLY','results':results,'traces':traces,'method':'Paired independent shortage scenarios, shadow reviewer, no fallback on rejected selection, common order/DC outcome random draws. Kill switch not active in comparative replay; tested separately. No real deliveries or overrides. API errors counted and comparisons with missing model outputs not valid for AI effectiveness.'}
