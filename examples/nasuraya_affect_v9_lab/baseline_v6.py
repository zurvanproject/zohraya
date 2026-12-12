"""V6: independent synthetic reference quorum and contextual rating prediction.
Offline, nonsexual, no actions. Source groups and time are assumed harness metadata,
not authenticated identities. Never use as real consent or sensory inference.
"""
from dataclasses import dataclass, asdict, replace
from copy import deepcopy
from statistics import median
from itertools import combinations
from baseline_v5 import Engine as V5, unpack, MAX_EVENTS, MAX_REVISIONS
from baseline_v4 import DEFAULT_GROUPS
from baseline_v3 import Frame, Signal, CONTEXTS, unit

REFERENCE_GROUPS={'ref_a':'a','ref_b':'b','ref_b_copy':'b','ref_c':'c'}
REF_TOL=.08
REF_TTL=4  # frames of provisional operation following a fresh quorum

@dataclass(frozen=True)
class Reference:
    source: str
    value: float
    step: int
    valid: bool=True
    def check(self):
        if self.source not in REFERENCE_GROUPS or not unit(self.value) or type(self.step) is not int or self.step<1 or type(self.valid) is not bool:
            raise ValueError('invalid synthetic reference')

def check_refs(refs, step):
    if type(refs) is not tuple or len(refs)>len(REFERENCE_GROUPS):raise ValueError('reference schema')
    for r in refs:
        if not isinstance(r,Reference):raise ValueError('reference type')
        r.check()
        if r.step>step:raise ValueError('future reference')
    if len({r.source for r in refs})!=len(refs):raise ValueError('duplicate reference')

def quorum(refs, step):
    check_refs(refs,step)
    groups={}
    for r in refs:
        if r.valid and r.step==step:groups.setdefault(REFERENCE_GROUPS[r.source],[]).append(r.value)
    reps={g:median(v) for g,v in groups.items() if max(v)-min(v)<=REF_TOL}
    # A disputed group is not silently discarded from the majority denominator.
    candidates=[]
    for n in range(2,len(reps)+1):
        for names in combinations(sorted(reps),n):
            v=[reps[g] for g in names]
            if max(v)-min(v)<=REF_TOL and n>len(groups)/2:candidates.append((names,median(v)))
    if not candidates:return None, 'no_quorum' if len(groups)<2 else 'reference_disagreement', []
    largest=max(len(x[0]) for x in candidates); winners=[x for x in candidates if len(x[0])==largest]
    if len(winners)!=1:return None,'ambiguous_quorum',[]
    names,value=winners[0];return value,'verified_quorum',list(names)

class Engine:
    VERSION='6.0-synthetic'
    def __init__(self,profile=None,groups=None,provisional_ttl=REF_TTL):
        if type(provisional_ttl) is not int or not 0<=provisional_ttl<=REF_TTL:raise ValueError('invalid provisional TTL')
        self._ttl=provisional_ttl
        self._inner=V5(profile,DEFAULT_GROUPS if groups is None else groups)
        self._profile=deepcopy(self._inner._profile);self._groups=deepcopy(self._inner._groups)
        self._events=[];self._last_quorum=None;self._ratings={c:[0,0.] for c in CONTEXTS}
    @property
    def core(self):return self._inner.core
    def predict_preference(self,context):
        if context not in CONTEXTS:raise ValueError('invalid context')
        n,total=self._ratings[context]
        if n:
            return {'estimate':(total+1)/(n+2),'mode':'local','n':n,'uncertain':n<10}
        others=[(n,t/n) for c,(n,t) in self._ratings.items() if c!=context and n>=10]
        if len(others)>=2 and max(m for n,m in others)-min(m for n,m in others)<=.10:
            avg=sum(m for n,m in others)/len(others)
            return {'estimate':.5+.65*(avg-.5),'mode':'tentative_transfer','n':sum(n for n,m in others),'uncertain':True}
        return {'estimate':.5,'mode':'neutral','n':0,'uncertain':True}
    def _apply(self,f,refs,step):
        pred=self.predict_preference(f.context)
        a,reason,votes=quorum(refs,step)
        if f.stop or not f.authorized:
            a=None;reason='gate_closed';votes=[]
        elif a is not None:
            self._last_quorum=step
        elif reason in ('reference_disagreement','ambiguous_quorum'):
            self._last_quorum=None
        recent=self._last_quorum is not None and step-self._last_quorum<=self._ttl
        provisional=a is None and reason=='no_quorum' and recent
        # No stale reference value is reused as current quality.
        blocked=a is None and not provisional
        r=self._inner.tick(replace(f,signals=()) if blocked else f,a)
        if not f.stop and f.authorized and r['accepted']:
            self._ratings[f.context][0]+=1;self._ratings[f.context][1]+=f.preference
        r.update(reference_status='provisional' if provisional else reason,reference_votes=votes,
                 preference_prediction=pred,reference_age=None if self._last_quorum is None else step-self._last_quorum)
        return r
    def tick(self,f,refs=()):
        f.check();step=len(self._events)+1;check_refs(refs,step)
        if step>MAX_EVENTS:raise OverflowError('ledger capacity')
        if f.stop or not f.authorized:
            f=replace(f,signals=(),cue=0.,novelty=0.,preference=.5);refs=()
        r=self._apply(f,refs,step)
        self._events.append({'id':step,'revisions':[{'frame':asdict(f),'refs':[asdict(x) for x in refs]}]})
        r.update(event_id=step,revision=1);return r
    def checkpoint(self):
        return {'version':self.VERSION,'calibration':deepcopy(self._profile),'groups':deepcopy(self._groups),'provisional_ttl':self._ttl,'events':deepcopy(self._events)}
    def snapshot(self):
        return {'inner':self._inner.snapshot(),'last_quorum':self._last_quorum,'ratings':deepcopy(self._ratings)}
    @classmethod
    def restore(cls,data):
        if not isinstance(data,dict) or set(data)!={'version','calibration','groups','provisional_ttl','events'} or data['version']!=cls.VERSION:raise ValueError('invalid checkpoint')
        events=data['events']
        if not isinstance(events,list) or len(events)>MAX_EVENTS:raise ValueError('invalid ledger')
        e=cls(data['calibration'],data['groups'],data['provisional_ttl'])
        for step,event in enumerate(events,1):
            if not isinstance(event,dict) or set(event)!={'id','revisions'} or type(event['id']) is not int or event['id']!=step:raise ValueError('event sequence')
            revs=event['revisions']
            if not isinstance(revs,list) or not 1<=len(revs)<=MAX_REVISIONS:raise ValueError('revision count')
            base=None
            for rev in revs:
                if not isinstance(rev,dict) or set(rev)!={'frame','refs'} or not isinstance(rev['refs'],list):raise ValueError('revision schema')
                f=unpack(rev['frame'])
                try:refs=tuple(Reference(**r) for r in rev['refs'])
                except TypeError as exc:raise ValueError('reference schema') from exc
                check_refs(refs,step)
                invariant=replace(f,signals=())
                if base is None:base=invariant
                elif base!=invariant:raise ValueError('immutable fields changed')
                if f.stop or not f.authorized:
                    if len(revs)!=1 or refs or f.signals or f.cue!=0 or f.novelty!=0 or f.preference!=.5:raise ValueError('denied event data')
            e._apply(f,refs,step)
        e._events=deepcopy(events);return e
    def correct(self,event_id,signals,refs=()):
        if type(event_id) is not int or not 1<=event_id<=len(self._events):raise ValueError('unknown event')
        check_refs(refs,event_id)
        d=self.checkpoint();revs=d['events'][event_id-1]['revisions'];f=unpack(revs[-1]['frame'])
        if not f.authorized or f.stop:raise ValueError('gate closed')
        if len(revs)>=MAX_REVISIONS:raise OverflowError('revision capacity')
        f=replace(f,signals=signals);f.check();revs.append({'frame':asdict(f),'refs':[asdict(x) for x in refs]})
        new=self.restore(d);self.__dict__.update(new.__dict__)
        return {'event_id':event_id,'revision':len(revs),'replayed_events':len(self._events),'action_authorized':False}
