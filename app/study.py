"""Resumable paired synthetic pilot. Real model outputs only; no network in baseline.
One case = same order, same candidates, same outcome random draws in each arm.
"""
from .simulation import cases,rng
from .engine import authorize,score,rate
from .agent import recommend,AgentError
import random

VERSION='paired-v2'

def comparator(o,cs):
    feasible=[c for c in cs if authorize(o,c)['approved']]
    return min(feasible,key=lambda c:(score(c,True),c['id'])) if feasible else None

def observe(o,c,seed):
    gate=authorize(o,c); approved=gate['approved'];out=dict(selected=c['id'] if c else None,approved=approved,failed=gate['failed'],completed=0,late=0,stockout=0,reassigned=int(approved),reviewed=int(c is not None),override=0,extra_cost_pct=0.0)
    # Independent, fixed human review rubric; does not optimize either strategy or see outcomes.
    # A reviewer would challenge an infeasible proposal or fragile inventory buffer.
    out['override']=int(c is not None and (not approved or c.get('cover',0)<2))
    if approved:
        r=rng(seed,o['Order_ID'],c['dc'],'outcome'); delivery=max(0,c['expected']+r.gauss(0,max(.15,(c['p90']-c['expected'])/1.28155)))
        demand=max(0,r.gauss(c['demand']*2,c['demand']*.65));out.update(stockout=int(demand>c['after']),extra_cost_pct=c['cost'],delivery_days=delivery)
        out['completed']=1-out['stockout'];out['late']=int(out['completed'] and delivery>5)
    out['unfulfilled']=1-out['completed'];out['late_or_unfulfilled']=out['late']+out['unfulfilled'];return out

def one(seed,index,request=None):
    o,cs,notes,scenario=list(cases(index+1,seed))[-1]
    baseline=observe(o,comparator(o,cs),seed)
    try:
        d=(request or recommend)(o,cs,notes,False)
        model=observe(o,d['selected'],seed)
        return dict(version=VERSION,seed=seed,index=index,order=o['Order_ID'],scenario=scenario,baseline=baseline,gemini=model,decision=d,candidates=cs,notes=notes)
    except Exception as exc:
        # No imputation or fake result. Failure is a separate operational outcome.
        return dict(version=VERSION,seed=seed,index=index,order=o['Order_ID'],scenario=scenario,baseline=baseline,gemini=None,error=str(exc)[:200] if isinstance(exc,AgentError) else 'Agent error; safe escalation')

def summarize(rows):
    paired=[r for r in rows if r.get('gemini') is not None]
    def arm(key):
        a=[r[key] for r in paired]; n=len(a);s=lambda k:sum(x[k] for x in a)
        return dict(n=n,completed=s('completed'),reassigned=s('reassigned'),reviewed=s('reviewed'),late=s('late'),stockout=s('stockout'),override=s('override'),unfulfilled=s('unfulfilled'),late_or_unfulfilled=s('late_or_unfulfilled'),sla_rate=rate(s('late'),s('completed')),stockout_rate=rate(s('stockout'),s('reassigned')),override_rate=rate(s('override'),s('reviewed')),late_or_unfulfilled_rate=rate(s('late_or_unfulfilled'),n),extra_cost_pct_sum=s('extra_cost_pct'))
    b,g=arm('baseline'),arm('gemini');n=len(paired)
    delta=[r['baseline']['late_or_unfulfilled']-r['gemini']['late_or_unfulfilled'] for r in paired];mean=rate(sum(delta),n)
    interval=None
    if n>=20:
        r=random.Random(9184);boot=sorted(sum(r.choices(delta,k=n))/n for _ in range(1000));interval=[boot[25],boot[974]]
    # Operational view: an API failure is an unresolved order, not a model decision.
    operational={'attempted':len(rows),'baseline_adverse':sum(r['baseline']['late_or_unfulfilled'] for r in rows),'gemini_adverse_including_api_errors':sum(r['gemini']['late_or_unfulfilled'] if r.get('gemini') is not None else 1 for r in rows)}
    return dict(version=VERSION,operational=operational,paired_bootstrap_95=interval,attempted=len(rows),valid_pairs=n,api_errors=len(rows)-n,baseline=b,gemini=g,paired_late_or_unfulfilled_reduction=mean,gemini_better=sum(x>0 for x in delta),baseline_better=sum(x<0 for x in delta),ties=sum(x==0 for x in delta),
                strata={s:{'n':sum(r['scenario']==s for r in paired),'baseline_adverse':sum(r['baseline']['late_or_unfulfilled'] for r in paired if r['scenario']==s),'gemini_adverse':sum(r['gemini']['late_or_unfulfilled'] for r in paired if r['scenario']==s)} for s in sorted({r['scenario'] for r in paired})},
                method='Synthetic independent shortage cases; feasible adaptive baseline; both arms share facts, hard authorization and outcome draws. Shadow reviewer challenges infeasible options or cover below two days. No human fallback in replay. Valid pairs exclude API errors, which are separately reported; not evidence of production performance.')
