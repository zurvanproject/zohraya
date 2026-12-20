"""V9: synthetic general affect and contextual rating research, offline only.
No external action, real preference inference, consent inference or personal data.
Reuse V8 sensory/affect stack and revision ledger unchanged. All thresholds are
engineering assumptions, not calibrated human probabilities.
"""
from copy import deepcopy
from statistics import median, mean
from math import sqrt
from baseline_v8 import Engine as V8, PreferenceBank as Bank8
from baseline_v6 import CONTEXTS
from baseline_v3 import clip

WINDOW = 20  # most recent closed episode IDs, not wall-clock seconds
MIN_TRACE = 3
RMS_LIMIT = .012
PEAK_LIMIT = .025
MIN_DYNAMIC = .08


def trace_vector(f):
    # Observable verified sensory values only. No rating, group label or target.
    values=[s.quality for s in f.signals if s.valid and s.confidence>=.2]
    return (median(values), f.cue, f.novelty) if values else None


def dependency(a,b):
    """Conservative near-copy heuristic; NOT authentication of independence."""
    if len(a)!=len(b) or len(a)<MIN_TRACE:return None
    if min(max(x[0] for x in t)-min(x[0] for x in t) for t in (a,b))<MIN_DYNAMIC:return None
    diffs=[abs(x-y) for u,v in zip(a,b) for x,y in zip(u,v)]
    # Sensory component must also agree; constant cue/novelty must not dilute it.
    sensory=[abs(u[0]-v[0]) for u,v in zip(a,b)]
    rms=sqrt(mean(d*d for d in sensory))
    if rms<=RMS_LIMIT and max(diffs)<=PEAK_LIMIT:return rms
    return None


class PreferenceBank(Bank8):
    def __init__(self,short_policy):
        super().__init__(short_policy)
        self.short_weight=.60 if short_policy=='balanced' else .50
        for d in self.contexts.values():d.update(residuals=[],rate=0.,last_event='unobserved',recent=[],trend_slope=None)
        self.traces=[]
    def noise(self,d):
        return max(.02,median(d['residuals']) if d['residuals'] else .02)
    def predict(self,c):
        p=super().predict(c);d=self.contexts[c];noise=self.noise(d)
        # Bounded uncertainty index, not a posterior probability/confidence interval.
        u=1. if not d['mature'] else clip(.10+2*noise+.65*min(1.,sum(w for _,w in d['pending'])/3))
        p.update(uncertainty_index=u,noise_scale=noise,learning_rate=d['rate'],
                 pending_weight=sum(w for _,w in d['pending']),last_update=d['last_event'],trend_slope=d['trend_slope'])
        return p
    def update_episode(self,c,value,group,n,trace,ep,spread):
        if group is None:return 'discarded_unknown_origin',None
        if group in self.used:return 'discarded_repeated_origin',None
        if n<2:return 'discarded_insufficient_verified',None
        self.traces=[t for t in self.traces if ep-t['episode']<=WINDOW]
        # Compare against previously eligible episodes across contexts, not just labels.
        for t in self.traces:
            distance=dependency(trace,t['trace'])
            if distance is not None:
                self.used[group]=c
                return 'suspected_trace_dependency',dict(episode=t['episode'],rms=distance,heuristic=True)
        self.traces.append(dict(episode=ep,trace=deepcopy(trace)))
        self.used[group]=c
        d=self.contexts[c];d['rate']=0.
        if spread>.12:
            return 'discarded_unstable_episode',None
        d['episodes']+=1
        w=1. if n>=3 else self.short_weight
        d['trend_slope']=None
        d['recent'].append((value,w));del d['recent'][:-7]
        noise=self.noise(d)
        def finish(status):
            d['last_event']=status;return status,None
        if not d['mature']:
            h=d['warmup'];h.append((value,w))
            if len(h)>=3 and sum(w for _,w in h)>=3:
                d['estimate']=median(v for v,_ in h);d['mature']=True
                d['residuals']=[abs(v-d['estimate']) for v,_ in h][-8:];h.clear()
                return finish('initial_preference_confirmed')
            return finish('warming_up')
        delta=value-d['estimate'];p=d['pending'];threshold=max(.18,min(.30,3.5*noise))
        # Robust short-window trend (median pairwise slope). Only full, eligible
        # episodes enter this path; the abrupt-change test remains separate.
        recent=d['recent']
        if len(recent)>=6 and all(weight==1 for _,weight in recent):
            v=[x for x,_ in recent];slopes=[(v[j]-v[i])/(j-i) for i in range(len(v)) for j in range(i+1,len(v))]
            slope=median(slopes);intercept=median(x-i*slope for i,x in enumerate(v))
            mad=median(abs(x-(intercept+i*slope)) for i,x in enumerate(v))
            concordance=mean((q*slope)>0 for q in slopes)
            if .018<=abs(slope)<=.12 and abs(slope)*(len(v)-1)>=.13 and concordance>=.72 and mad<=.085:
                target=clip(intercept+(len(v)-1)*slope)
                trend_delta=target-d['estimate']
                if trend_delta*slope>0:
                    rate=.85/(1+3*mad)
                    change=max(-.11,min(.11,rate*trend_delta))
                    d['estimate']=clip(d['estimate']+change);d['rate']=rate;d['trend_slope']=slope
                    p.clear();d['direction']=0;d['streak']=0
                    d['residuals'].append(mad);del d['residuals'][:-8]
                    return finish('robust_trend_update')
        if abs(delta)>threshold:
            side=1 if delta>0 else -1
            if p and (p[0][0]>d['estimate'])!=(delta>0):p.clear()
            p.append((value,w))
            while len(p)>1 and max(v for v,_ in p)-min(v for v,_ in p)>.14:p.pop(0)
            # Noise raises the evidence threshold. Short episodes alone need >=6 votes.
            required=2.85+min(.9,5*noise)
            short_only=all(weight<1 for _,weight in p)
            if len(p)>=3 and sum(weight for _,weight in p)>=required and (not short_only or len(p)>=6):
                d['estimate']=median(v for v,_ in p);d['residuals']=[abs(v-d['estimate']) for v,_ in p][-8:];d['recent']=p[-7:]
                p.clear();d['shifts']+=1;d['direction']=0;d['streak']=0
                return finish('shift_confirmed')
            d['direction']=0;d['streak']=0
            return finish('shift_pending')
        p.clear();side=0 if abs(delta)<=max(.025,noise*.8) else (1 if delta>0 else -1)
        d['streak']=d['streak']+1 if side and side==d['direction'] else int(bool(side));d['direction']=side
        # More noise -> slower update; repeated directional inliers -> faster update.
        reliability=1/(1+3*noise)
        rate=(.12+.55*min(1.,max(0,d['streak']-1)/3))*reliability*w
        d['rate']=rate
        change=max(-.085,min(.085,rate*delta));d['estimate']=clip(d['estimate']+change)
        d['residuals'].append(abs(delta));del d['residuals'][:-8]
        return finish('adaptive_update')


class Engine(V8):
    VERSION='9.0-synthetic'
    def _reset(self):
        self._bank=PreferenceBank(self._short_policy);self._active=None;self._closed=0
    def _forecast(self,c):
        p=self.predict_preference(c);a=self._active
        h=a['ratings'] if a and a['context']==c and not a['void'] else []
        t=median(h) if h else None
        spread=median(abs(x-t) for x in h) if h else None
        # A diagnostic one-step rating forecast, never a permission or a new training target.
        weight=0. if len(h)<2 else min(.85,len(h)/(len(h)+2))*(1-min(1.,4*spread))
        if t is not None:weight=min(.85,weight*(1+.4*p['uncertainty_index']))
        return dict(estimate=clip(p['estimate'] if t is None else (1-weight)*p['estimate']+weight*t),
                    stable_estimate=p['estimate'],transient_estimate=t,transient_weight=weight,
                    stable_uncertainty=p['uncertainty_index'],verified_history=len(h))
    def _observe(self,f,episode,end,group,accepted,status):
        # Before adding current frame: genuinely causal forecast for benchmark.
        forecast=self._forecast(f.context) if f.authorized and not f.stop else None
        if self._active is None:self._active=dict(id=episode,context=f.context,group=group,ratings=[],trace=[],void=False)
        a=self._active
        if f.stop or not f.authorized:a['void']=True;a['ratings'].clear();a['trace'].clear()
        if not a['void'] and accepted and status=='verified_quorum':
            a['ratings'].append(f.preference);v=trace_vector(f)
            if v is not None:a['trace'].append(v)
        transient=median(a['ratings']) if a['ratings'] else None
        spread=median(abs(x-transient) for x in a['ratings']) if transient is not None else None
        state='open';match=None
        # Alignment is a read-only comparison. Does not rewrite affect, ratings or authorization.
        prior=self.predict_preference(f.context)
        alignment=dict(transient=transient,stable_before=prior['estimate'],
                       discrepancy=None if transient is None else abs(transient-prior['estimate']),
                       uncertainty=prior['uncertainty_index'],within_episode_mad=spread,scope='diagnostic_only')
        if end:
            if a['void']:state='discarded_gate'
            elif len(a['ratings'])<2:state='discarded_insufficient_verified'
            else:state,match=self._bank.update_episode(a['context'],transient,group,len(a['ratings']),a['trace'],episode,spread)
            self._active=None;self._closed=episode
        return dict(episode_status=state,episode_id=episode,verified_ratings=len(a['ratings']),
                    transient_estimate=transient,stable_preference=self.predict_preference(f.context),
                    rating_forecast_before=forecast,affective_alignment=alignment,dependency_match=match)
    def tick(self,f,refs=(),*,episode,end=False,group=None):
        r=super().tick(f,refs,episode=episode,end=end,group=group)
        alignment=r['affective_alignment']
        alignment['computed_state']={k:r[k] for k in ('wanting','liking','activation','satisfaction')}
        alignment['forecast_error']=None
        if r['accepted'] and r['reference_status']=='verified_quorum' and r['rating_forecast_before'] is not None:
            alignment['forecast_error']=f.preference-r['rating_forecast_before']['estimate']
        return r
    def snapshot(self):
        d=super().snapshot();d['dependency_traces']=deepcopy(self._bank.traces);return d
