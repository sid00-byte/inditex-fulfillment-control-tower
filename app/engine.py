"""Deterministic rules, data joins and policy. No model output is authoritative."""
import json, math
from pathlib import Path
from datetime import datetime
DATA=Path(__file__).resolve().parents[1]/'data'
POLICY={'age':30,'capacity':90,'p90':5,'stockout':.02,'sla':.05,'override':.15,'volume':.25,'min_n':20}
STRATEGIES=('priority','weighted','adaptive','gemini','hybrid','gemini_numeric')
def load(name): return json.loads((DATA/(name+'.json')).read_text())
def num(x): return type(x) in (int,float) and math.isfinite(x) and x>=0
def units(x): return type(x) is int and x>=0
def validate(o):
    try: age=(datetime.fromisoformat(o['Validation_Time'])-datetime.fromisoformat(o['Local_Last_Update'])).total_seconds()/60
    except (ValueError,TypeError,KeyError): age=None
    checks={'record':o.get('Record_Exists')=='Y','mapping':o.get('SKU_Map_OK')=='Y','quantity':units(o.get('Local_Qty')) and units(o.get('Order_Qty')) and 0<o['Order_Qty']<=o['Local_Qty'],'freshness':num(age) and age<=POLICY['age'],'status':o.get('Inventory_Status')=='Fulfillable','duplicate':o.get('Duplicate_Event_OK')=='Y'}
    # Trusted intake exception flag, never inferred from model output or arbitrary report text.
    if 'Operational_Review_Required' in o:
        checks['operational_clearance']=o['Operational_Review_Required'] is False
    failures=[k for k,v in checks.items() if not v]
    valid_quantity=units(o.get('Local_Qty')) and units(o.get('Order_Qty')) and o['Order_Qty']>0
    valid_operational_flag=('Operational_Review_Required' not in o or type(o['Operational_Review_Required']) is bool)
    route='CONFIRM' if not failures else 'AGENT' if set(failures)<={'quantity','operational_clearance'} and valid_quantity and valid_operational_flag else 'HUMAN'
    return {'result':'PASS' if not failures else 'EXCEPTION','checks':checks,'failed':failures,'route':route,'age':age}
def generate(o, source=None):
    s=source or load('lab3'); sku=o['SKU']; qty=o['Order_Qty']; out=[]
    for oid,dc,mode,expected,p90,cost,work,confidence in s['lanes']:
        if oid!=o['Order_ID']: continue
        inv=next((x for x in s['inventory'] if x[:2]==[dc,sku]),None)
        sales=next((x[2] for x in s['sales_7d'] if x[:2]==[dc,sku]),[])
        repl=next((x for x in s['replenishment'] if x[:2]==[dc,sku]),None)
        available=inv[2] if inv else None; demand=sum(sales)/len(sales) if sales else None
        after=available-qty if units(available) and units(qty) else None
        projected=after+repl[2] if after is not None and mode=='WAIT' and repl and repl[4]=='Y' else after
        out.append(dict(id=mode+':'+dc,dc=dc,mode=mode,sku=sku,available=available,after=after,projected_after=projected,age=inv[4] if inv else None,status=inv[3] if inv else None,capacity=inv[5] if inv else None,expected=expected,p90=p90,cost=cost,workload=work,confidence=confidence,cover=round(projected/demand,4) if projected is not None and demand else None,demand=demand,eta=repl[3] if repl else None,disruption=0))
    return out
def authorize(o,c,state='ACTIVE'):
    qty=o.get('Order_Qty'); a=c or {}; p=POLICY
    checks={'candidate':bool(c) and a.get('sku')==o.get('SKU') and a.get('dc')!=o.get('Assigned_Local_DC'),'immediate_reassign':a.get('mode')=='REASSIGN','stock':units(qty) and qty>0 and units(a.get('available')) and a['available']>=qty,'freshness':num(a.get('age')) and a['age']<=p['age'],'status':a.get('status')=='Fulfillable','capacity':num(a.get('capacity')) and a['capacity']<=p['capacity'],'sla_p90':num(a.get('p90')) and a['p90']<=p['p90'],'no_verified_disruption':a.get('disruption')==0,'control':state=='ACTIVE'}
    if 'extra_approval' in a:checks['extra_approval']=a['extra_approval'] is True
    return {'approved':all(checks.values()),'checks':checks,'failed':[k for k,v in checks.items() if not v]}
def score(c,adaptive=False):
    # Absolute scales, documented; no test outcome leakage. Unknown evidence penalized.
    def n(k,d): return c[k] if num(c.get(k)) else d
    return .35*n('p90',20)/5+.15*n('expected',20)/5+.15*n('cost',100)/20+.15*n('capacity',100)/90+.20/(1+n('cover',0))+(2*n('disruption',1) if adaptive else 0)
def select(cs,strategy):
    if not cs:return None
    if strategy=='priority': return next((c for c in cs if c['mode']=='REASSIGN' and units(c['available']) and c['available']>0),None)
    return min(cs,key=lambda c:(score(c,strategy=='adaptive'),c['id']))
def rate(n,d):return n/d if d else None
def monitor(metrics):
    triggers=[]
    if metrics.get('critical',0)>0:triggers.append('CRITICAL_CONTROL_FAILURE')
    for key,den,threshold in [('stockout','reassignments','stockout'),('sla','completed','sla'),('override','reviewed','override'),('auto','orders','volume')]:
        if metrics.get(den,0)>=POLICY['min_n'] and metrics.get(key,0)/metrics[den]>POLICY[threshold]:triggers.append(key.upper()+'_RATE')
    return triggers
