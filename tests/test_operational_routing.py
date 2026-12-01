"""v0.16 regression: varied inputs, operational routing, and independent authorization."""
import pytest
from app import store, context_challenge as cc
from app.engine import load, validate


def inputs():
    return list(cc.integrated_inputs(load('Lab2_Test_Input')[4]))


def test_diversified_cases_and_consistent_candidate_snapshots():
    rows=inputs()
    assert len(rows)==7
    assert len({o['SKU'] for o,_,_ in rows})==5
    assert len({o['Assigned_Local_DC'] for o,_,_ in rows})==3
    assert [(o['Order_Qty'],o['Local_Qty']) for o,_,_ in rows]==[(3,1),(5,7),(4,6),(6,2),(4,0),(8,3),(3,1)]
    for o,c,opts in rows:
        assert validate(o)['route']=='AGENT'
        assert c['order']['Local_Qty']==o['Local_Qty']
        assert all(a['sku']==o['SKU'] and a['dc']!=o['Assigned_Local_DC'] for a in opts)
        for a in opts:
            assert a['after']==(a['available']-o['Order_Qty'] if a['available'] is not None else None)
            assert a['demand']>0


@pytest.mark.parametrize('case_id',['CTX-02','CTX-03'])
def test_sufficient_stock_with_verified_exception_never_auto_confirms(case_id):
    o,_,_=next(row for row in inputs() if row[0]['Order_ID']==case_id)
    r=validate(o)
    assert r['checks']['quantity'] is True
    assert r['failed']==['operational_clearance'] and r['route']=='AGENT'
    assert validate(dict(o,Operational_Review_Required=False))['route']=='CONFIRM'
    # Fail-closed: malformed flag or data integrity failures take priority.
    for changes in ({'Operational_Review_Required':'Y'},{'Duplicate_Event_OK':'N'},{'SKU_Map_OK':'N'},{'Local_Last_Update':None},{'Order_Qty':0}):
        assert validate(dict(o,**changes))['route']=='HUMAN'
    assert validate(dict(o,Local_Qty=0))['route']=='AGENT'


def test_sufficient_stock_without_verified_flag_does_not_get_rerouted_by_free_text():
    o=load('Lab2_Test_Input')[0]
    assert validate(dict(o,Demo_Context=['unverified incident report']))['route']=='CONFIRM'


def test_operational_exception_sandbox_never_debits_blocked_local_dc():
    run=store.run_demo('adaptive',n=17)
    rows={r['order']:r for r in run['orders']}
    for oid in ['CTX-02','CTX-03']:
        r=rows[oid]
        assert r['rpa']['route']=='AGENT' and r['action']=='HUMAN_REVIEW'
        assert r['governance']['approved'] is False
    with store.db.connect() as c:
        tx=list(c.execute(store.select(store.transactions).where(store.transactions.c.run==run['run'])).mappings())
        assert not any(t['order_id'] in ('CTX-02','CTX-03') for t in tx)
    assert store.state()=='ACTIVE'


def test_v016_cohort_id_isolated_from_older_saved_runs():
    assert store.sample_fixture(17)=='demo_17_v016'
