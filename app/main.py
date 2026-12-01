import os,secrets,json,queue,threading
from pathlib import Path
from contextlib import contextmanager
from functools import wraps
from typing import Literal, Optional
from reset_db import reset as reset_local_database
from fastapi import FastAPI,HTTPException,Depends,Header
from fastapi.responses import FileResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from . import store
from .engine import STRATEGIES,load,POLICY,monitor
from .simulation import experiment
app=FastAPI(title='Inditex Fulfillment Control Tower · academic sandbox')
STATIC=Path(__file__).resolve().parents[1]/'static'
app.mount('/assets',StaticFiles(directory=STATIC),name='assets')
store.init()
# Single-process local sandbox: allow manual pause during a workflow, but never
# delete its records while any mutating operation is in flight.
_operation_lock=threading.Lock()
_active_operations=0
LOCAL_DB=Path(__file__).resolve().parents[1]/'inditex.db'
@contextmanager
def mutation():
    global _active_operations
    with _operation_lock:_active_operations+=1
    try:yield
    finally:
        with _operation_lock:_active_operations-=1

def guarded(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        with mutation():return fn(*args,**kwargs)
    return wrapped

def reset_available():
    if store.db.url.get_backend_name()=='postgresql':
        return bool(os.getenv('DEMO_TOKEN'))
    return (not os.getenv('RENDER') and store.db.url.get_backend_name()=='sqlite'
            and bool(store.db.url.database) and Path(store.db.url.database).resolve()==LOCAL_DB.resolve())

def access(x_demo_token:str=Header(default='')):
    token=os.getenv('DEMO_TOKEN','')
    if (os.getenv('RENDER') or token) and (not token or not secrets.compare_digest(x_demo_token,token)):raise HTTPException(401,'Sandbox operator token required')
@app.get('/')
def home():return FileResponse(STATIC/'index.html')
@app.get('/health')
def health():return {'status':'ok','sandbox':True}
@app.get('/api/state',dependencies=[Depends(access)])
def info(n:Optional[int]=None):
    if n is not None and n not in (10,17,50,100,500):raise HTTPException(400,'Unknown sample size')
    f=store.sample_fixture(n) if n is not None else None
    return {'control':store.state(),'policy':POLICY,'latest':store.latest(fixture=f),'latest_by_method':{m:store.latest(m,f) for m in ('adaptive','gemini')},'value_by_method':store.value_by_method(f),'control_detail':store.control_detail(),'reset_available':reset_available(),'live_enabled':os.getenv('GEMINI_FREE_TIER_CONFIRMED')=='yes' and bool(os.getenv('GEMINI_API_KEY')) and bool(os.getenv('GEMINI_MODEL'))}
@app.get('/api/backbone',dependencies=[Depends(access)])
def backbone():return {'orders':load('Orders'),'regional':load('Regional_Inventory'),'local':load('Local_Inventory'),'lab3':load('lab3')}
class Run(BaseModel):strategy:str='adaptive';live_news:bool=False;positive:bool=False;historical:bool=False;governed_monitor:bool=False;n:Literal[10,17,50,100,500]=10
@app.post('/api/run',dependencies=[Depends(access)])
@guarded
def run(r:Run):
    if r.strategy not in STRATEGIES:raise HTTPException(400,'Unknown strategy')
    return store.run_demo(r.strategy,False,r.positive,r.historical,n=r.n,governed_monitor=r.governed_monitor)
class StreamRun(Run):
    n:Literal[10,17,50,100,500]=17
@app.post('/api/run-stream',dependencies=[Depends(access)])
def run_stream(r:StreamRun):
    if r.strategy not in ('adaptive','gemini'):raise HTTPException(400,'Unknown demo method')
    if r.n not in (10,17) or r.positive or r.historical:raise HTTPException(400,'The presentation workflow uses the fixed 17-order demonstration (legacy ten-order requests also supported)')
    # No automatic paid search or additional AI calls. Progress is emitted by the same engine.
    q=queue.Queue()
    def worker():
        try:
            with mutation():
                result=store.run_demo(r.strategy,False,r.positive,r.historical,progress=q.put,n=r.n)
                q.put({'type':'complete','run':result})
        except Exception:
            q.put({'type':'error','message':'Workflow interrupted. Committed actions remain in the audit log. Inspect the latest run before retrying.'})
        finally:q.put(None)
    def stream():
        threading.Thread(target=worker,daemon=True).start()
        while True:
            try:item=q.get(timeout=10)
            except queue.Empty:
                yield json.dumps({'type':'heartbeat'})+'\n'
                continue
            if item is None:break
            yield json.dumps(item,allow_nan=False)+'\n'
    return StreamingResponse(stream(),media_type='application/x-ndjson',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
@app.post('/api/retry-failed/{run_id}',dependencies=[Depends(access)])
def retry_failed(run_id:str):
    q=queue.Queue()
    def worker():
        try:
            with mutation():q.put({'type':'complete','run':store.retry_failed(run_id,q.put)})
        except ValueError as e:q.put({'type':'error','message':str(e)})
        except Exception:q.put({'type':'error','message':'Retry interrupted. Previously committed orders remain in the audit log.'})
        finally:q.put(None)
    def stream():
        threading.Thread(target=worker,daemon=True).start()
        while True:
            try:item=q.get(timeout=10)
            except queue.Empty:
                yield json.dumps({'type':'heartbeat'})+'\n';continue
            if item is None:break
            yield json.dumps(item,allow_nan=False)+'\n'
    return StreamingResponse(stream(),media_type='application/x-ndjson',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

class Control(BaseModel):target:str;reason:str=Field(min_length=8,max_length=1000)
@app.post('/api/control',dependencies=[Depends(access)])
@guarded
def control(r:Control):
    try:return {'state':store.transition(r.target,r.reason)}
    except ValueError as e:raise HTTPException(400,str(e))
@app.get('/api/audit',dependencies=[Depends(access)])
def audit():return store.list_audit()
@app.get('/api/reviews',dependencies=[Depends(access)])
def reviews():return store.list_reviews()
class Review(BaseModel):reason:str=Field(min_length=8,max_length=1000)
@app.post('/api/reviews/{rid}',dependencies=[Depends(access)])
@guarded
def review(rid:str,r:Review):
    try:store.review(rid,r.reason);return {'status':'reviewed'}
    except ValueError as e:raise HTTPException(400,str(e))
class Experiment(BaseModel):n:int=Field(default=1000,ge=1,le=5000);seed:int=41;live:bool=False;live_limit:int=Field(default=3,ge=1,le=10)
@app.post('/api/experiment',dependencies=[Depends(access)])
@guarded
def exp(r:Experiment):
    if r.live and os.getenv('GEMINI_FREE_TIER_CONFIRMED')!='yes':raise HTTPException(400,'Live free-tier access not enabled')
    x=experiment(r.n,r.seed,r.live,r.live_limit);store.save_experiment(x);return x
class Metrics(BaseModel):critical:int=Field(default=0,ge=0);stockout:int=Field(default=0,ge=0);reassignments:int=Field(default=0,ge=0);sla:int=Field(default=0,ge=0);completed:int=Field(default=0,ge=0);override:int=Field(default=0,ge=0);reviewed:int=Field(default=0,ge=0);auto:int=Field(default=0,ge=0);orders:int=Field(default=0,ge=0)
@app.post('/api/reflect-test',dependencies=[Depends(access)])
@guarded
def reflect(r:Metrics):
    v=r.model_dump()
    if any(v[a]>v[b] for a,b in [('stockout','reassignments'),('sla','completed'),('override','reviewed'),('auto','orders')]):raise HTTPException(400,'Invalid numerator')
    return store.reflect_test(v)

class Study(BaseModel):seed:int=41;batch:int=Field(default=1,ge=1,le=3)
@app.get('/api/study',dependencies=[Depends(access)])
def get_study(seed:int=41):return store.study_progress(seed,os.getenv('GEMINI_MODEL','unconfigured'))
@app.post('/api/study',dependencies=[Depends(access)])
@guarded
def run_study(r:Study):
    if os.getenv('GEMINI_FREE_TIER_CONFIRMED')!='yes' or not os.getenv('GEMINI_API_KEY') or not os.getenv('GEMINI_MODEL'):raise HTTPException(400,'Configure a confirmed free-tier key and model first')
    try:return store.run_study(r.seed,os.environ['GEMINI_MODEL'],r.batch)
    except ValueError as e:raise HTTPException(400,str(e))

class ResetRequest(BaseModel):confirmation:Literal['RESET']
@app.post('/api/reset',dependencies=[Depends(access)])
def reset_database(r:ResetRequest):
    if not reset_available():raise HTTPException(403,'Reset requires the default local sandbox or an authenticated PostgreSQL sandbox')
    with _operation_lock:
        if _active_operations:raise HTTPException(409,'A workflow, comparison, or control operation is running. Finish it before resetting.')
        try:
            if store.db.url.get_backend_name()=='postgresql':
                archive_id=store.reset_hosted_database()
                return {'status':'reset','backup':archive_id,'control':'ACTIVE'}
            backup=reset_local_database(LOCAL_DB)
        except Exception as e:
            raise HTTPException(500,'Reset failed. Existing records were not intentionally cleared; check database connectivity, permissions and storage.') from e
        return {'status':'reset','backup':backup.name if backup else None,'control':'ACTIVE'}

@app.get('/api/reset-archive/{archive_id}',dependencies=[Depends(access)])
def reset_archive(archive_id:str):
    if not os.getenv('DEMO_TOKEN'):raise HTTPException(403,'Archive access requires an operator token')
    result=store.get_reset_archive(archive_id)
    if result is None:raise HTTPException(404,'Archive not found')
    return result

# Additional contextual study is read-only and separate from the original lab cohort.
from . import context_challenge as contextual
class ContextRun(BaseModel):
    case_id:str
    live:bool=False
@app.get('/api/context-challenge',dependencies=[Depends(access)])
def context_cases():
    return {'version':contextual.VERSION,'cases':[contextual.public_case(c) for c in contextual.cases()],
            'live_enabled':os.getenv('GEMINI_FREE_TIER_CONFIRMED')=='yes' and bool(os.getenv('GEMINI_API_KEY')) and bool(os.getenv('GEMINI_MODEL')),
            'latest_results':store.latest_context_results(contextual.VERSION)}
@app.post('/api/context-challenge',dependencies=[Depends(access)])
@guarded
def context_run(r:ContextRun):
    c=contextual.get_case(r.case_id)
    if c is None:raise HTTPException(404,'Unknown seeded case')
    if r.live and not (os.getenv('GEMINI_FREE_TIER_CONFIRMED')=='yes' and os.getenv('GEMINI_API_KEY') and os.getenv('GEMINI_MODEL')):raise HTTPException(400,'Configure confirmed free-tier Gemini first')
    result=contextual.evaluate(c,r.live,store.state())
    # Gate again if autonomy was paused during the model request. Study never writes stock.
    if store.state()!='ACTIVE':
        for key in ('baseline','control','gemini'):
            arm=result.get(key)
            if arm and arm.get('gate'):
                arm['gate']['approved']=False;arm['gate']['checks']['control']=False
                if 'control' not in arm['gate']['failed']:arm['gate']['failed'].append('control')
                arm['action']='HUMAN_REVIEW';arm['final_dc']=None
        result['control_interrupted']=True
    result['recorded_at']=store.now();result['model']=os.getenv('GEMINI_MODEL') if r.live else None
    store.save_experiment(result)
    return result
