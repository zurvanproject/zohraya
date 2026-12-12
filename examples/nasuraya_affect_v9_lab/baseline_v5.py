"""V5: offline synthetic affect memory, revision replay and reference monitoring.
Only artificial observations. No action, real-world consent inference, or network.
"""
from copy import deepcopy
from dataclasses import asdict, replace
from baseline_v4 import Engine as V4, fit_reference, validated, DEFAULT_GROUPS
from baseline_v3 import Frame, Signal, CHANNELS, SCALARS, unit

BAD=.15
GOOD=.08
BAD_N=2
GOOD_N=3
MAX_EVENTS=2000
MAX_REVISIONS=8


def unpack(d):
    if not isinstance(d,dict) or set(d)!=set(asdict(Frame())): raise ValueError('frame schema')
    d=deepcopy(d)
    if not isinstance(d['signals'],(list,tuple)): raise ValueError('signal schema')
    try: d['signals']=tuple(Signal(**s) for s in d['signals']); f=Frame(**d); f.check()
    except (TypeError,AttributeError) as e: raise ValueError('invalid frame') from e
    return f


def check_reference(r):
    if r is not None and not unit(r): raise ValueError('reference must be in [0,1]')


class Engine:
    VERSION='5.0-synthetic'
    def __init__(self,profile=None,groups=None):
        self._profile,self._groups=validated(fit_reference([]) if profile is None else profile,DEFAULT_GROUPS if groups is None else groups)
        self._events=[]
        self._reset()

    def _reset(self):
        self._engine=V4(self._profile,self._groups)
        self._monitor={c:dict(bad=0,good=0,quarantined=False) for c in CHANNELS}

    @property
    def core(self): return self._engine.core

    def _apply(self,f,reference):
        # Reference only from the independent synthetic benchmark harness.
        # Never update trust or affect from an unauthorized or stopped frame.
        blocked={}
        if f.authorized and not f.stop:
            for s in f.signals:
                m=self._monitor[s.channel]
                if reference is not None and s.valid and s.confidence>=.2:
                    err=abs(s.quality-reference)
                    if err>BAD:
                        m['bad']=min(BAD_N,m['bad']+1);m['good']=0
                        if m['bad']>=BAD_N:m['quarantined']=True
                        blocked[s.channel]='reference_mismatch'
                    elif err<=GOOD:
                        m['good']=min(GOOD_N,m['good']+1);m['bad']=0
                        if m['good']>=GOOD_N:m['quarantined']=False
                    else:
                        m['bad']=m['good']=0
                if m['quarantined']:blocked[s.channel]='reference_quarantine'
        r=self._engine.tick(replace(f,signals=tuple(s for s in f.signals if s.channel not in blocked)))
        r['reference_present']=reference is not None
        r['reference_exclusions']=blocked
        r['quarantined']=[c for c,m in self._monitor.items() if m['quarantined']]
        return r

    def tick(self,f,reference=None):
        f.check();check_reference(reference)
        if len(self._events)>=MAX_EVENTS: raise OverflowError('ledger capacity; explicit offline review required')
        # Do not retain raw signals from denied/stopped inputs in the ledger.
        if f.stop or not f.authorized:
            f=replace(f,signals=(),cue=0.,novelty=0.,preference=.5);reference=None
        r=self._apply(f,reference)
        self._events.append({'id':len(self._events)+1,'revisions':[{'frame':asdict(f),'reference':reference}]})
        r['event_id']=len(self._events);r['revision']=1
        return r

    def correct(self,event_id,signals,reference=None):
        """Correct only the synthetic sensory record, not historical gates/preferences.
        Recompute all dependent state. Superseded records are audit-only.
        """
        if type(event_id) is not int or not 1<=event_id<=len(self._events): raise ValueError('unknown event')
        check_reference(reference)
        event=self._events[event_id-1];old=unpack(event['revisions'][-1]['frame'])
        if old.stop or not old.authorized: raise ValueError('denied event cannot be revised')
        if len(event['revisions'])>=MAX_REVISIONS: raise OverflowError('revision capacity')
        f=replace(old,signals=signals);f.check()
        candidate=deepcopy(self._events)
        candidate[event_id-1]['revisions'].append({'frame':asdict(f),'reference':reference})
        # Build and validate a separate replay before replacing current state.
        new=self._from_events(self._profile,self._groups,candidate)
        self._engine,self._monitor,self._events=new._engine,new._monitor,new._events
        return {'event_id':event_id,'revision':len(self._events[event_id-1]['revisions']),'replayed_events':len(self._events),'action_authorized':False}

    def snapshot(self):
        return {'core':self.core.checkpoint(),'monitor':deepcopy(self._monitor)}

    def checkpoint(self):
        return {'version':self.VERSION,'calibration':deepcopy(self._profile),'groups':deepcopy(self._groups),'events':deepcopy(self._events)}

    @classmethod
    def _from_events(cls,profile,groups,events):
        if not isinstance(events,list) or len(events)>MAX_EVENTS: raise ValueError('ledger size')
        e=cls(profile,groups)
        for i,event in enumerate(events,1):
            if not isinstance(event,dict) or set(event)!={'id','revisions'} or type(event['id']) is not int or event['id']!=i:raise ValueError('event sequence')
            revs=event['revisions']
            if not isinstance(revs,list) or not 1<=len(revs)<=MAX_REVISIONS:raise ValueError('revision size')
            base=None
            for rev in revs:
                if not isinstance(rev,dict) or set(rev)!={'frame','reference'}:raise ValueError('revision schema')
                f=unpack(rev['frame']);ref=rev['reference'];check_reference(ref)
                invariant=replace(f,signals=())
                if base is None:base=invariant
                elif base!=invariant:raise ValueError('revision changed immutable fields')
                if f.stop or not f.authorized:
                    if len(revs)!=1 or f.signals or ref is not None or f.cue!=0 or f.novelty!=0 or f.preference!=.5:raise ValueError('denied event data')
            e._apply(f,ref)
        e._events=deepcopy(events)
        return e

    @classmethod
    def restore(cls,data):
        if not isinstance(data,dict) or set(data)!={'version','calibration','groups','events'} or data['version']!=cls.VERSION:raise ValueError('invalid checkpoint')
        return cls._from_events(data['calibration'],data['groups'],data['events'])
