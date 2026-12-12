"""Offline, synthetic, nonsexual affect model. No actions, network or user memory."""
from dataclasses import dataclass, asdict, field
import math
from copy import deepcopy

CHANNELS = ('audio', 'visual', 'texture')
CONTEXTS = ('quiet', 'active', 'neutral')
SCALARS = ('wanting', 'liking', 'satisfaction', 'activation')

def unit(x):
    return type(x) in (int,float) and math.isfinite(x) and 0 <= x <= 1

def clip(x): return max(0., min(1.,x))
def mix(old,new,rate): return clip(old + rate*(new-old))

@dataclass(frozen=True)
class Signal:
    channel: str
    quality: float
    confidence: float
    valid: bool = True
    def check(self):
        if self.channel not in CHANNELS or not unit(self.quality) or not unit(self.confidence) or type(self.valid) is not bool:
            raise ValueError('invalid signal')

@dataclass(frozen=True)
class Frame:
    context: str = 'neutral'
    signals: tuple = ()
    cue: float = 0.
    novelty: float = 0.
    preference: float = .5  # explicit synthetic rating, never inferred permission
    authorized: bool = False
    stop: bool = False
    def check(self):
        if self.context not in CONTEXTS or not all(unit(x) for x in (self.cue,self.novelty,self.preference)):
            raise ValueError('invalid frame')
        if type(self.authorized) is not bool or type(self.stop) is not bool or type(self.signals) is not tuple:
            raise ValueError('invalid gate or signals')
        if len(self.signals)>len(CHANNELS): raise ValueError('too many signals')
        for s in self.signals:
            if not isinstance(s,Signal): raise ValueError('invalid signal type')
            s.check()
        if len({s.channel for s in self.signals})!=len(self.signals): raise ValueError('duplicate channel')

@dataclass
class State:
    wanting: float=0.
    liking: float=0.
    satisfaction: float=0.
    activation: float=0.
    expectation: dict=field(default_factory=dict)
    habituation: dict=field(default_factory=dict)
    step: int=0

class Engine:
    VERSION='3.0-synthetic'
    def __init__(self): self.state=State()
    def tick(self,f):
        f.check(); s=self.state; s.step+=1
        for k in s.habituation: s.habituation[k]*=.94
        if f.stop or not f.authorized: return self.rest('not_authorized_or_stop')
        valid=[x for x in f.signals if x.valid and x.confidence>=.2]
        if not valid: return self.rest('no_reliable_signal')
        strong=[x.quality for x in valid if x.confidence>=.75]
        if strong and max(strong)-min(strong)>.45: return self.rest('conflicting_evidence')
        # Confidence is an assumed synthetic reliability, not a measured inverse variance.
        valid.sort(key=lambda x:x.channel)
        total=sum(x.confidence for x in valid)
        weights=[x.confidence/total for x in valid]
        key=lambda x:f.context+'/'+x.channel
        prior=sum(w*s.expectation.get(key(x),.5) for x,w in zip(valid,weights))
        estimate=sum(w*x.quality for x,w in zip(valid,weights))
        spread=sum(w*(x.quality-estimate)**2 for x,w in zip(valid,weights))**.5
        # Learn outcome in its context; not intrinsic value or permission.
        reward=sum(w*x.quality*f.preference*(1-.65*s.habituation.get(key(x),0.)) for x,w in zip(valid,weights))
        s.wanting=mix(s.wanting,.50*f.cue+.30*prior+.15*f.novelty-.35*s.satisfaction,.4)
        s.liking=mix(s.liking,reward,.4)
        s.activation=mix(s.activation,.55*f.cue+.25*f.novelty,.35)
        s.satisfaction=mix(s.satisfaction,s.liking,.2)
        for x in valid:
            k=key(x); h=s.habituation.get(k,0.)
            local=x.quality*f.preference*(1-.65*h)
            s.expectation[k]=mix(s.expectation.get(k,.5),local,.2*x.confidence)
            s.habituation[k]=clip(h+.2*x.quality*(1-h)*x.confidence)
        return self.result(True,'synthetic_update', estimate, prior, reward-prior, spread, [x.channel for x in valid])
    def rest(self,reason):
        s=self.state
        s.wanting*=.55; s.liking*=.30; s.activation*=.50; s.satisfaction*=.95
        return self.result(False,reason,None,None,None,None,[])
    def result(self,accepted,reason,estimate,prior,error,spread,used):
        return dict(step=self.state.step, **{k:getattr(self.state,k) for k in SCALARS}, accepted=accepted,reason=reason,estimate=estimate,prior=prior,prediction_error=error,disagreement=spread,used_channels=used,subjective_claim=False,action_authorized=False)
    def checkpoint(self): return {'version':self.VERSION,'state':asdict(self.state)}
    @classmethod
    def restore(cls,data):
        if not isinstance(data,dict) or set(data)!= {'version','state'} or data['version']!=cls.VERSION: raise ValueError('invalid version')
        d=deepcopy(data['state'])
        if not isinstance(d,dict) or set(d)!=set(asdict(State())): raise ValueError('invalid state schema')
        if type(d['step']) is not int or d['step']<0 or not all(unit(d[k]) for k in SCALARS): raise ValueError('invalid state')
        keys={c+'/'+m for c in CONTEXTS for m in CHANNELS}
        for k in ('expectation','habituation'):
            if not isinstance(d[k],dict) or not set(d[k])<=keys or not all(unit(v) for v in d[k].values()): raise ValueError('invalid memory')
        if set(d['expectation'])!=set(d['habituation']): raise ValueError('inconsistent memory')
        e=cls(); e.state=State(**d); return e
