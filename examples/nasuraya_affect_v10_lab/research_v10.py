"""Offline diagnostic sidecar over the exact upstream V9. No action dispatcher."""
from dataclasses import asdict,dataclass,field
from statistics import median
import paths
from copy import deepcopy
from math import isfinite
from pleasure_engine import Engine as V9, dependency, trace_vector
from baseline_v3 import CONTEXTS,clip
from baseline_v5 import MAX_EVENTS,unpack

@dataclass(frozen=True)
class Evidence:
    # Fields originate from the synthetic harness provenance registry.
    # No real independence/authenticity is inferred from a string.
    episode:int
    context:str
    raw:str|None
    pipeline:str|None
    epoch:int
    kind:str='observation'  # or delayed_review

@dataclass(frozen=True)
class IndependentReview:
    episode:int
    context:str
    epoch:int
    raw:str
    pipeline:str
    rating:float
    # Test fixture only. Independence is a conditional claim.
@dataclass
class Context:
    estimate:float=.50
    mature:bool=False
    warm:list=field(default_factory=list)
    recent:list=field(default_factory=list)
    candidate:list=field(default_factory=list)
    residual:list=field(default_factory=list)
    last:str='insufficient'
    gain:float=0.
    tracks:dict=field(default_factory=dict)

class Metacognition:
    def __init__(self,independent_review_required=True):
        self.independent_review_required=independent_review_required
        self.review_roots=set()
        self.by={k:Context() for k in CONTEXTS}; self.raw=set();self.traces=[];self.last=0

    def summary(self,c):
        d=self.by[c]
        return dict(estimate=d.estimate,mature=d.mature,status=d.last,gain=d.gain,hypotheses=deepcopy(d.tracks),
                    provisional_count=len(d.candidate))

    def conclude(self,ep,c,ratings,trace,closed,e,w=None):
        if ep!=self.last+1:raise ValueError('episode out of order')
        self.last=ep
        d=self.by[c];d.gain=0.
        matches=[x for x in reversed(self.traces[-20:]) if dependency(trace,x[2]) is not None]
        similar=next(iter(matches),None)
        known=type(e) is Evidence and (e.episode,e.context)==(ep,c) and type(e.epoch) is int and e.epoch>=0 and all(
            type(s) is str and 0<len(s)<=80 for s in (e.raw,e.pipeline)) and e.kind in ('observation','delayed_review')
        v=median(ratings) if ratings else None
        spread=median(abs(x-v) for x in ratings) if v is not None else None
        n=len(ratings)
        d.tracks=dict(temporary=dict(observed_deviation=None if v is None else abs(v-d.estimate),short_episode=n==2,
                                     unresolved=True),
                      sustained=dict(unique_full=0,span=None,uncertainty_index=1.,verified_followup=False),
                      dependence=dict(similar_to=similar[0] if similar else None,
                                      disposition='unresolved',independence_authenticated=False))
        def finish(status,dep=None):
            d.last=status
            if dep:d.tracks['dependence']['disposition']=dep
            return self.summary(c)
        if closed:
            d.candidate.clear()
            return finish('closed_by_gate')
        if not known:
            return finish('provisional_unknown_origin')
        if e.raw in self.raw or e.raw in self.review_roots:
            return finish('repeated_raw','known_repeated_raw')
        if n<2 or spread>.12:
            return finish('provisional_insufficient_or_unstable','not_assessed')
        self.raw.add(e.raw)
        if any(x[1]==e.pipeline for x in matches):
            return finish('provisional_shared_pipeline','known_shared_pipeline')
        self.traces.append((ep,e.pipeline,tuple(trace)))
        d.tracks['dependence']['disposition']='separate_declared_roots' if similar else 'distinct_observation'
        noise=max(.025,median(d.residual[-8:]) if d.residual else .025)
        strong=n>=3
        review=e.kind=='delayed_review'
        if review and self.independent_review_required:
            seen_pipelines={t[1] for t in self.traces[-20:]}
            valid=(type(w) is IndependentReview and (w.episode,w.context,w.epoch)==(ep,c,e.epoch)
                and all(type(z) is str and 0<len(z)<=80 for z in (w.raw,w.pipeline))
                and w.raw not in self.raw and w.raw not in self.review_roots and w.pipeline not in seen_pipelines
                and type(w.rating) in (float,int) and isfinite(w.rating) and 0<=w.rating<=1)
            if valid:
                self.review_roots.add(w.raw)
                if abs(w.rating-v)>.14:
                    d.candidate.clear()
                    d.tracks['temporary']['review_evidence']='independent_disagreement'
                    return finish('provisional_conflicting_followup')
            review=bool(valid)
            d.tracks['temporary']['review_evidence']='independent_agreement' if review else 'not_available'
        if not d.mature:
            if strong:
                d.warm.append((v,e.epoch))
                if len({x[1] for x in d.warm})>=3:
                    d.estimate=median(x[0] for x in d.warm);d.mature=True;d.warm.clear()
                    return finish('prior_established')
            return finish('warming_up')
        # A short episode contributes a transient observation but never votes
        # on a stable change without a subsequent full-strength review.
        delta=v-d.estimate
        if not strong:
            return finish('transient_only')
        if abs(delta)<.035:
            d.candidate.clear();d.recent.clear();d.residual.append(abs(delta)); del d.residual[:-8]
            return finish('matches_stable_estimate')
        direction=1 if delta>0 else -1
        if d.candidate and d.candidate[-1][1]!=direction:d.candidate.clear()
        if d.candidate and e.epoch-d.candidate[0][2]>8:d.candidate.clear()
        if d.candidate and e.epoch<=d.candidate[-1][2]:return finish('provisional_same_epoch')
        d.candidate.append((v,direction,e.epoch,review));del d.candidate[:-7]
        vals=d.candidate
        sp=vals[-1][2]-vals[0][2]
        if len(vals)>=3:
            deviations=[abs(vals[i][0]-vals[i-1][0]) for i in range(1,len(vals))]
            variation=median(deviations)
        else: variation=1.
        quality=1/(1+3.5*noise+2*variation)
        u=clip(.12+noise*2+variation+.5/max(1,len(vals)))
        d.tracks['sustained']=dict(unique_full=len(vals),span=sp,uncertainty_index=u,
                                   verified_followup=any(z[3] for z in vals))
        if len(vals)<3 or sp<2:return finish('provisional_temporal')
        # Full-length evidence supports ordinary gradual learning. An abrupt
        # shift requires a delayed independent synthetic re-observation.
        target=median(z[0] for z in vals[-3:])
        if abs(target-d.estimate)>.26 and not any(z[3] for z in vals):
            return finish('provisional_needs_delayed_review')
        if variation>.17:return finish('provisional_unstable_trend')
        d.gain=.72*quality
        raw=d.gain*(target-d.estimate)
        d.estimate=clip(d.estimate+max(-.15,min(.15,raw)))
        d.tracks['temporary']['unresolved']=False
        return finish('stable_update')

class V10Workspace:
    """V9 produces the analogous affect state; only the V10 bank estimates stable preference."""
    VERSION='10.0-synthetic-sidecar'
    def __init__(self,profile=None,independent_review_required=True):
        if type(independent_review_required) is not bool:raise ValueError('review mode')
        self.v9=V9(profile);self.meta=Metacognition(independent_review_required);self.active=None
        self.marks=[]
    def _project(self,f,episode,end,accepted,status,evidence,review):
        if self.active is None:self.active=dict(ratings=[],trace=[],closed=False)
        x=self.active
        if f.stop or not f.authorized:x['closed']=True;x['ratings'].clear();x['trace'].clear()
        if not x['closed'] and accepted and status=='verified_quorum':
            x['ratings'].append(f.preference);v=trace_vector(f)
            if v is not None:x['trace'].append(v)
        if end:
            m=self.meta.conclude(episode,f.context,x['ratings'],x['trace'],x['closed'],evidence,review)
            self.active=None;return m
        return self.meta.summary(f.context)
    def tick(self,f,refs,*,episode,end,group,evidence=None,review=None):
        for x,t in ((evidence,Evidence),(review,IndependentReview)):
            if x is not None and type(x) is not t:raise ValueError('metadata type')
        r=self.v9.tick(f,refs,episode=episode,end=end,group=group)
        # No raw metadata is written for episodes the independent gate closes.
        e,w=(None,None) if f.stop or not f.authorized or not end or (self.active and self.active['closed']) else (evidence,review)
        self.marks.append(dict(evidence=asdict(e) if e else None,review=asdict(w) if w else None))
        m=self._project(f,episode,end,r['accepted'],r['reference_status'],e,w)
        assert not r['action_authorized'] and not r['subjective_claim']
        return dict(episode=episode,v9=r,v10=m,action_authorized=False,subjective_claim=False)
    def checkpoint(self):
        return dict(version=self.VERSION,mode=self.meta.independent_review_required,
                    core=self.v9.checkpoint(),marks=deepcopy(self.marks))
    def _replay(self):
        # The site uses the documented immutable episode/revision shape of the
        # exact pinned V9 with its verified per-frame replay classification.
        core=self.v9; mode=self.meta.independent_review_required
        self.meta=Metacognition(mode);self.active=None
        if len(core._inner._events)>MAX_EVENTS or len(self.marks)!=len(core._marks) or len(self.marks)!=len(core._inner.trace):
            raise ValueError('inconsistent checkpoint ledger')
        for q,a,m,(accepted,status) in zip(core._inner._events,core._marks,self.marks,core._inner.trace):
            if type(m) is not dict or set(m)!={'evidence','review'}:raise ValueError('metadata schema')
            f=unpack(q['revisions'][-1]['frame'])
            if (not a['end'] or f.stop or not f.authorized or (self.active and self.active['closed'])) and any(x is not None for x in m.values()):
                raise ValueError('closed/unended metadata')
            e=Evidence(**m['evidence']) if m['evidence'] is not None else None
            w=IndependentReview(**m['review']) if m['review'] is not None else None
            self._project(f,a['episode'],a['end'],accepted,status,e,w)
    @classmethod
    def restore(cls,data):
        if type(data) is not dict or set(data)!={'version','mode','core','marks'} or data['version']!=cls.VERSION:
            raise ValueError('V10 checkpoint schema')
        if type(data['marks']) is not list:raise ValueError('V10 marks')
        obj=cls(independent_review_required=data['mode'])
        obj.v9=V9.restore(data['core']);obj.marks=deepcopy(data['marks']);obj._replay()
        return obj
    def correct(self,event_id,signals,refs):
        # Prepare then swap. Neither original history nor any outside file is edited.
        candidate=self.restore(self.checkpoint())
        receipt=candidate.v9.correct(event_id,signals,refs)
        candidate._replay();self.__dict__.update(candidate.__dict__)
        return dict(receipt,scope='synthetic_integrated_replay',action_authorized=False)
