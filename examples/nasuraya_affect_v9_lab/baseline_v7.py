"""V7: offline general affect, episode-level synthetic preference estimation.
No external actions, sexual content, real consent inference or personal data.
Episode identity/independence and explicit ratings are supplied by the harness.
"""
from copy import deepcopy
from statistics import median
from baseline_v6 import Engine as V6, Reference, Frame, Signal, CONTEXTS
from baseline_v5 import MAX_EVENTS, unpack

MIN_VERIFIED=3
MIN_EPISODES=3
WINDOW=9
SHIFT=.20
SHIFT_SPREAD=.12

class ReplayV6(V6):
    """Use unchanged V6 sensing/core; observe results during validated replay."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.trace=[]
    def _apply(self,f,refs,step):
        r=super()._apply(f,refs,step)
        self.trace.append((r['accepted'],r['reference_status']))
        return r

class PreferenceBank:
    def __init__(self):
        self.contexts={c:dict(history=[],pending=[],episodes=0,shifts=0) for c in CONTEXTS}
    def predict(self,c):
        d=self.contexts[c];h=d['history']; mature=len(h)>=MIN_EPISODES
        return dict(estimate=median(h) if mature else .5,mode='stable' if mature else 'insufficient_episodes',
                    n=d['episodes'],window_n=len(h),uncertain=not mature or bool(d['pending']),pending=len(d['pending']),shifts=d['shifts'])
    def update(self,c,value):
        d=self.contexts[c];h=d['history'];p=d['pending'];d['episodes']+=1
        if len(h)>=MIN_EPISODES and abs(value-median(h))>SHIFT:
            side=value>median(h)
            if p and (p[0]>median(h))!=side:p.clear()
            p.append(value)
            if len(p)>=MIN_EPISODES:
                if max(p)-min(p)<=SHIFT_SPREAD:
                    d['history']=p.copy();p.clear();d['shifts']+=1
                    return 'shift_confirmed'
                del p[:-2]
            return 'shift_pending'
        p.clear();h.append(value);del h[:-WINDOW]
        return 'episode_committed'

class Engine:
    VERSION='7.0-synthetic'
    def __init__(self,profile=None,groups=None,provisional_ttl=4):
        self._inner=ReplayV6(profile,groups,provisional_ttl)
        self._marks=[];self._reset()
    def _reset(self):
        self._bank=PreferenceBank();self._active=None;self._closed=0
    @property
    def core(self):return self._inner.core
    def predict_preference(self,context):
        if context not in CONTEXTS:raise ValueError('invalid context')
        return self._bank.predict(context)
    def _check_mark(self,f,episode,end):
        if type(episode) is not int or episode<1 or type(end) is not bool:raise ValueError('invalid episode marker')
        if self._active is None:
            if episode!=self._closed+1:raise ValueError('episode must be new and sequential')
        elif episode!=self._active['id'] or f.context!=self._active['context']:
            raise ValueError('active episode must close before a new episode/context')
    def _observe(self,f,episode,end,accepted,status):
        if self._active is None:
            self._active=dict(id=episode,context=f.context,ratings=[],void=False)
        a=self._active
        if f.stop or not f.authorized:
            a['void']=True;a['ratings'].clear()
        if not a['void'] and accepted and status=='verified_quorum':
            a['ratings'].append(f.preference)
        transient=median(a['ratings']) if a['ratings'] else None
        state='open'
        if end:
            if a['void']:state='discarded_gate'
            elif len(a['ratings'])<MIN_VERIFIED:state='discarded_insufficient_verified'
            else:state=self._bank.update(a['context'],transient)
            self._active=None;self._closed=episode
        return dict(episode_status=state,episode_id=episode,verified_ratings=len(a['ratings']),
                    transient_estimate=transient,stable_preference=self.predict_preference(f.context))
    def tick(self,f,refs=(),*,episode,end=False):
        f.check();self._check_mark(f,episode,end)
        r=self._inner.tick(f,refs)
        self._marks.append(dict(episode=episode,end=end))
        r.pop('preference_prediction',None) # V6 running average is diagnostic, not V7 preference.
        r.update(self._observe(f,episode,end,r['accepted'],r['reference_status']))
        return r
    def checkpoint(self):
        return dict(version=self.VERSION,inner=self._inner.checkpoint(),episode_marks=deepcopy(self._marks))
    def snapshot(self):
        return dict(inner=self._inner.snapshot(),preference=deepcopy(self._bank.contexts),active=deepcopy(self._active),closed=self._closed)
    def _replay_preferences(self):
        self._reset()
        events=self._inner._events
        if len(events)!=len(self._marks) or len(events)!=len(self._inner.trace):raise ValueError('episode ledger mismatch')
        for event,mark,(accepted,status) in zip(events,self._marks,self._inner.trace):
            if not isinstance(mark,dict) or set(mark)!={'episode','end'}:raise ValueError('episode marker schema')
            f=unpack(event['revisions'][-1]['frame'])
            self._check_mark(f,mark['episode'],mark['end'])
            self._observe(f,mark['episode'],mark['end'],accepted,status)
    @classmethod
    def restore(cls,data):
        if not isinstance(data,dict) or set(data)!={'version','inner','episode_marks'} or data['version']!=cls.VERSION:raise ValueError('invalid checkpoint')
        marks=data['episode_marks']
        if not isinstance(marks,list) or len(marks)>MAX_EVENTS:raise ValueError('invalid episode ledger')
        e=cls();e._inner=ReplayV6.restore(data['inner']);e._marks=deepcopy(marks);e._replay_preferences();return e
    def correct(self,event_id,signals,refs=()):
        candidate=self.restore(self.checkpoint())
        receipt=candidate._inner.correct(event_id,signals,refs)
        candidate._replay_preferences()
        self.__dict__.update(candidate.__dict__)
        return receipt
