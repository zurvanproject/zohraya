"""Matched synthetic benchmark, identical sensor inputs for both versions."""
import json, random, statistics
from pathlib import Path
from baseline_v4 import fit_reference
from baseline_v5 import Engine as V5
from baseline_v6 import Engine as V6, Reference, Frame, Signal, quorum
SEEDS=(101,211,307)
CHANNELS=('audio','visual','texture')
REGIMES=('clean','shared_drift','bad_single_reference','two_disagree','no_reference','all_corrupted','duplicate_group','reference_dropout')
def clip(v):return max(0.,min(1.,v))
def fit(seed):
    rng=random.Random(seed+10000);rows=[]
    for _ in range(120):
        t=rng.uniform(.25,.65);a=rng.gauss(0,.02);b=rng.gauss(0,.02)
        for c,n in zip(CHANNELS,(a,a,b)):rows.append((c,clip(t+n),t))
    return fit_reference(rows)
def frame(q,context='quiet',**kw):
    vals=[q]*3 if isinstance(q,(int,float)) else q
    return Frame(context,tuple(Signal(c,x,.95) for c,x in zip(CHANNELS,vals)),**dict({'cue':.5,'preference':.8,'authorized':True},**kw))
def anchors(q,step):return tuple(Reference('ref_'+c,q,step) for c in 'abc')
def dataset(seed,regime):
    rng=random.Random(seed+20000)
    for i in range(240):
        step=i+1;t=rng.uniform(.25,.55);a=rng.gauss(0,.02);b=rng.gauss(0,.02);drift=60<=i<160
        biased=drift and regime not in ('clean','two_disagree','duplicate_group','reference_dropout')
        bias=.25 if biased else 0.
        f=frame([clip(t+n+bias) for n in (a,a,b)]);refs=anchors(t,step) if i%5==0 else ()
        if regime=='no_reference':refs=()
        if drift and refs:
            if regime=='bad_single_reference':refs=(Reference('ref_a',t+.25,step),*refs[1:])
            elif regime=='two_disagree':refs=(Reference('ref_a',t+.25,step),Reference('ref_b',t,step))
            elif regime=='all_corrupted':refs=anchors(t+.25,step)
            elif regime=='duplicate_group':refs=(Reference('ref_b',t,step),Reference('ref_b_copy',t,step))
            elif regime=='reference_dropout':refs=()
        yield t,f,refs,('before' if i<60 else 'drift' if i<160 else 'recovery')
def score(e,data,mode):
    phases={p:dict(n=0,accepted=0,bad=0,good=0,errors=[],verified=0,provisional=0) for p in ('before','drift','recovery')}
    for step,(t,f,refs,p) in enumerate(data,1):
        if mode=='v5':r=e.tick(f,refs[0].value if refs else None)
        elif mode=='v5_quorum':r=e.tick(f,quorum(refs,step)[0])
        else:r=e.tick(f,refs)
        d=phases[p];d['n']+=1
        if r['accepted']:
            er=abs(r['estimate']-t);d['accepted']+=1;d['errors'].append(er);d['bad']+=er>.15;d['good']+=er<=.15
            d['verified']+=r.get('reference_status')=='verified_quorum';d['provisional']+=r.get('reference_status')=='provisional'
    return phases
def transfer(seed):
    rng=random.Random(seed+30000);e=V6(fit(seed))
    for i in range(40):
        e.tick(frame(.5,context='quiet' if i%2 else 'active',preference=.8+rng.uniform(-.03,.03)),anchors(.5,i+1))
    initial=e.predict_preference('neutral')
    for i in range(40,60):e.tick(frame(.5,context='neutral',preference=.2),anchors(.5,i+1))
    after=e.predict_preference('neutral')
    return {'seed':seed,'prediction':initial,'aligned_error':abs(initial['estimate']-.8),'neutral_baseline_aligned_error':.3,'reversed_error':abs(initial['estimate']-.2),'neutral_baseline_reversed_error':.3,'after_20_reversed':after,'after_error':abs(after['estimate']-.2)}
def main():
    runs=[];summary={}
    for regime in REGIMES:
        for s in SEEDS:
            data=list(dataset(s,regime));p=fit(s);runs.append({'regime':regime,'seed':s,'v5':score(V5(p),data,'v5'),'v5_quorum':score(V5(p),data,'v5_quorum'),'v6':score(V6(p),data,'v6'),'v6_strict':score(V6(p,provisional_ttl=0),data,'v6')})
        summary[regime]={}
        for v in ('v5','v5_quorum','v6','v6_strict'):
            summary[regime][v]={}
            for phase in ('before','drift','recovery'):
                rows=[r[v][phase] for r in runs if r['regime']==regime];d={k:sum(r[k] for r in rows) for k in ('n','accepted','bad','good','verified','provisional')};errs=[x for r in rows for x in r['errors']];d['mae']=statistics.mean(errs) if errs else None;summary[regime][v][phase]=d
    result={'scope':'synthetic matched sensor inputs; V5 uses first reference only (native API); V6 receives all references; different reference evidence, not equal-input algorithm-only comparison; error > .15; engineering thresholds; 8 regimes x 3 seeds x 240 x 4; V5 quorum ablation receives consensus of same reference evidence; V6 strict TTL=0','seeds':SEEDS,'summary':summary,'runs':runs,'preference_transfer': [transfer(s) for s in SEEDS]}
    Path(__file__).with_name('benchmark_results.json').write_text(json.dumps(result,indent=2));print(json.dumps({'summary':summary,'preference_transfer':result['preference_transfer']},indent=2))
if __name__=='__main__':main()
