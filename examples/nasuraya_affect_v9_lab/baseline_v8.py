"""V8: offline, synthetic general affect and contextual rating estimation.
Provenance is supplied by the test harness, NOT authenticated independence.
No external action, personal data, sexual content or inference of real consent.
"""
from copy import deepcopy
from statistics import median
import re, json
from baseline_v7 import ReplayV6
from baseline_v6 import CONTEXTS
from baseline_v5 import MAX_EVENTS, unpack

GROUP_RE=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',re.ASCII)
MIN_EVIDENCE=3.0
SHIFT=.20
SPREAD=.14
DEADBAND=.035
SHORT_WEIGHTS={'balanced':.75,'conservative':.5}

def check_group(group):
    if group is not None and (type(group) is not str or GROUP_RE.fullmatch(group) is None):
        raise ValueError('invalid synthetic provenance group')

class PreferenceBank:
    def __init__(self,short_policy):
        self.short_weight=SHORT_WEIGHTS[short_policy]
        self.contexts={c:dict(estimate=.5,warmup=[],pending=[],episodes=0,shifts=0,direction=0,streak=0,mature=False) for c in CONTEXTS}
        # One qualified vote per declared origin globally; bounded by MAX_EVENTS.
        self.used={}
    def predict(self,c):
        d=self.contexts[c]
        return dict(estimate=d['estimate'],mode='stable' if d['mature'] else 'insufficient_independent_evidence',
                    n=d['episodes'],uncertain=not d['mature'] or bool(d['pending']),pending=len(d['pending']),shifts=d['shifts'])
    def update(self,c,value,group,n):
        if group is None:return 'discarded_unknown_origin'
        if group in self.used:return 'discarded_repeated_origin'
        if n<2:return 'discarded_insufficient_verified'
        weight=1. if n>=3 else self.short_weight
        self.used[group]=c
        d=self.contexts[c];d['episodes']+=1
        if not d['mature']:
            h=d['warmup'];h.append((value,weight))
            if sum(w for _,w in h)>=MIN_EVIDENCE and len(h)>=3:
                d['estimate']=median(v for v,_ in h);d['mature']=True;h.clear()
                return 'initial_preference_confirmed'
            return 'warming_up'
        delta=value-d['estimate'];p=d['pending']
        if abs(delta)>SHIFT:
            side=1 if delta>0 else -1
            if p and (p[0][0]>d['estimate'])!=(delta>0):p.clear()
            p.append((value,weight))
            # Incompatible magnitudes do not establish a stable regime.
            while len(p)>1 and max(v for v,_ in p)-min(v for v,_ in p)>SPREAD:
                p.pop(0)
            if len(p)>=3 and sum(w for _,w in p)>=MIN_EVIDENCE:
                d['estimate']=median(v for v,_ in p);p.clear();d['shifts']+=1
                d['direction']=0;d['streak']=0
                return 'shift_confirmed'
            d['direction']=0;d['streak']=0
            return 'shift_pending'
        p.clear()
        side=0 if abs(delta)<=DEADBAND else (1 if delta>0 else -1)
        d['streak']=d['streak']+1 if side and side==d['direction'] else int(bool(side))
        d['direction']=side
        # Moderate, consistent drift tracks faster; single modest deviations have bounded influence.
        rate=.65 if d['streak']>=3 else .18
        change=max(-.075,min(.075,rate*weight*delta))
        d['estimate']=max(0.,min(1.,d['estimate']+change))
        return 'adaptive_update'

class Engine:
    VERSION='8.0-synthetic'
    def __init__(self,profile=None,groups=None,provisional_ttl=4,short_policy='balanced'):
        if type(short_policy) is not str or short_policy not in SHORT_WEIGHTS:raise ValueError('invalid short policy')
        self._short_policy=short_policy
        self._inner=ReplayV6(profile,groups,provisional_ttl)
        self._marks=[];self._reset()
    def _reset(self):
        self._bank=PreferenceBank(self._short_policy);self._active=None;self._closed=0
    @property
    def core(self):return self._inner.core
    def predict_preference(self,context):
        if context not in CONTEXTS:raise ValueError('invalid context')
        return self._bank.predict(context)
    def _check_mark(self,f,episode,end,group):
        check_group(group)
        if type(episode) is not int or episode<1 or type(end) is not bool:raise ValueError('invalid episode marker')
        if self._active is None:
            if episode!=self._closed+1:raise ValueError('episode must be new and sequential')
        elif episode!=self._active['id'] or f.context!=self._active['context'] or group!=self._active['group']:
            raise ValueError('active episode must preserve context and provenance')
    def _observe(self,f,episode,end,group,accepted,status):
        if self._active is None:
            self._active=dict(id=episode,context=f.context,group=group,ratings=[],void=False)
        a=self._active
        if f.stop or not f.authorized:
            a['void']=True;a['ratings'].clear()
        if not a['void'] and accepted and status=='verified_quorum':a['ratings'].append(f.preference)
        transient=median(a['ratings']) if a['ratings'] else None
        state='open'
        if end:
            if a['void']:state='discarded_gate'
            elif len(a['ratings'])<2:state='discarded_insufficient_verified'
            else:state=self._bank.update(a['context'],transient,group,len(a['ratings']))
            self._active=None;self._closed=episode
        return dict(episode_status=state,episode_id=episode,verified_ratings=len(a['ratings']),
                    transient_estimate=transient,stable_preference=self.predict_preference(f.context))
    def tick(self,f,refs=(),*,episode,end=False,group=None):
        f.check();self._check_mark(f,episode,end,group)
        r=self._inner.tick(f,refs)
        self._marks.append(dict(episode=episode,end=end,group=group))
        r.pop('preference_prediction',None)
        r.update(self._observe(f,episode,end,group,r['accepted'],r['reference_status']))
        return r
    def checkpoint(self):
        return json.loads(json.dumps(dict(version=self.VERSION,short_policy=self._short_policy,inner=self._inner.checkpoint(),episode_marks=deepcopy(self._marks)),allow_nan=False))
    def snapshot(self):
        return dict(inner=self._inner.snapshot(),preference=deepcopy(self._bank.contexts),used=deepcopy(self._bank.used),active=deepcopy(self._active),closed=self._closed)
    def _replay_preferences(self):
        self._reset();events=self._inner._events
        if len(events)!=len(self._marks) or len(events)!=len(self._inner.trace):raise ValueError('episode ledger mismatch')
        for event,mark,(accepted,status) in zip(events,self._marks,self._inner.trace):
            if not isinstance(mark,dict) or set(mark)!={'episode','end','group'}:raise ValueError('episode marker schema')
            f=unpack(event['revisions'][-1]['frame']);self._check_mark(f,mark['episode'],mark['end'],mark['group'])
            self._observe(f,mark['episode'],mark['end'],mark['group'],accepted,status)
    @classmethod
    def restore(cls,data):
        if not isinstance(data,dict) or set(data)!={'version','short_policy','inner','episode_marks'} or data['version']!=cls.VERSION:raise ValueError('invalid checkpoint')
        marks=data['episode_marks']
        if not isinstance(marks,list) or len(marks)>MAX_EVENTS:raise ValueError('invalid episode ledger')
        e=cls(short_policy=data['short_policy']);e._inner=ReplayV6.restore(data['inner']);e._marks=deepcopy(marks);e._replay_preferences();return e
    def correct(self,event_id,signals,refs=()):
        candidate=self.restore(self.checkpoint());receipt=candidate._inner.correct(event_id,signals,refs)
        candidate._replay_preferences();self.__dict__.update(candidate.__dict__);return receipt
