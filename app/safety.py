"""Per-decision failure circuit and verified, non-authoritative Sense feedback.
No elapsed-time or total-call budget. The active workflow owns the circuit;
standalone legacy research helpers remain usable outside that scope.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib,json

TRANSPORT_LIMIT=15
VALIDATION_LIMIT=5
STALL_LIMIT=8
TERMINAL_ORDER_LIMIT=3
WINDOW=100
_scope=ContextVar('fulfillment_safety_scope',default=None)

class CircuitOpen(Exception):
    def __init__(self,reason):
        super().__init__(reason)
        self.reason=reason

class Circuit:
    def __init__(self,check,trip,memory):
        self.check=check;self.trip=trip;self.memory=memory
        self.transport=0;self.invalid=0;self.stalled=0;self.seen=set()
    def ensure(self):
        if not self.check():raise CircuitOpen('Autonomy paused; model loop stopped at next safe boundary')
    def open(self,reason):
        self.trip(reason);raise CircuitOpen(reason)
    def transport_failure(self):
        self.transport+=1
        if self.transport>=TRANSPORT_LIMIT:self.open(f'{TRANSPORT_LIMIT} consecutive transient Gemini transport failures')
    def transport_success(self):
        self.transport=0
    def turn(self,responses,trace):
        # Only new trusted tool results count as progress; changes to rejected
        # text, reasoning, or repetitions of a known record do not reset the stall counter.
        records=[p.get('functionResponse',{}) for p in responses]
        rejected=any(p.get('response',{}).get('accepted') is False for p in records)
        self.invalid=self.invalid+1 if rejected else 0
        if self.invalid>=VALIDATION_LIMIT:self.open(f'{VALIDATION_LIMIT} consecutive invalid Gemini submissions')
        facts={hashlib.sha256(json.dumps({'name':p.get('name'),'data':p.get('response',{}).get('data')},sort_keys=True,default=str).encode()).hexdigest() for p in records if 'data' in p.get('response',{})}
        # A new dynamic tool result is useful progress; duplicate calls are not.
        if facts-self.seen:self.stalled=0;self.seen.update(facts)
        else:self.stalled+=1
        if self.stalled>=STALL_LIMIT:self.open(f'{STALL_LIMIT} consecutive Gemini turns without new tool evidence or a valid submission')

@contextmanager
def scope(check,trip,memory):
    token=_scope.set(Circuit(check,trip,memory))
    try:yield _scope.get()
    finally:_scope.reset(token)

def current():return _scope.get()
def ensure():
    if current():current().ensure()
def memory():return current().memory if current() else []
def transport_failure():
    if current():current().transport_failure()
def transport_success():
    if current():current().transport_success()
def turn(responses,trace):
    if current():
        try:current().turn(responses,trace)
        except CircuitOpen as e:
            e.validation_diagnostics=[x for x in trace if x.get('status')=='REJECTED_VALIDATION']
            raise
