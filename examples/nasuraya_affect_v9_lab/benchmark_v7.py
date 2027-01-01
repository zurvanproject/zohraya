"""Matched observations: V6 native frame average vs V7 episode estimator.
Synthetic quality/rating are supplied, not inferred real feelings.
"""
import json, random, statistics
from pathlib import Path
from baseline_v6 import Engine as V6
from baseline_v7 import Engine as V7
from benchmark_v6 import fit, frame, anchors, SEEDS

REGIMES=('stable','one_long_outlier','persistent_shift','provisional_outlier','new_context','short_episode','gate_interrupt','genuine_short_shift','correlated_episode_labels','gradual_shift')

def plans(regime):
    # (context, true stable preference, observed rating, verified schedule, length, interrupted)
    base=[('quiet',.8,.8,1,6,False)]*5
    if regime=='stable':return base+[('quiet',.8,.8,1,6,False)]*5
    if regime=='one_long_outlier':return base+[('quiet',.8,.1,1,90,False)]+[('quiet',.8,.8,1,6,False)]*2
    if regime=='persistent_shift':return base+[('quiet',.2,.2,1,6,False)]*6
    if regime=='provisional_outlier':return base+[('quiet',.8,.1,0,4,False)]+[('quiet',.8,.8,1,6,False)]*2
    if regime=='new_context':return base+[('active',.8,.8,1,6,False)]*5+[('neutral',.2,.2,1,6,False)]*5
    if regime=='short_episode':return base+[('quiet',.8,.1,1,2,False)]*5
    if regime=='gate_interrupt':return base+[('quiet',.8,.1,1,12,True)]
    if regime=='genuine_short_shift':return base+[('quiet',.2,.2,1,2,False)]*8
    if regime=='correlated_episode_labels':return base+[('quiet',.8,.1,1,6,False)]*6
    if regime=='gradual_shift':return base+[('quiet',p,p,1,6,False) for p in (.75,.7,.65,.6,.55,.5,.45,.4,.35,.3,.25,.2)]
    raise ValueError(regime)

def run(seed,regime):
    rng=random.Random(seed+70000); a=V6(fit(seed));b=V7(fit(seed));step=0;rows=[];accept_mismatch=0;accepted=[0,0]
    for ep,(c,target,rating,verified,n,stop) in enumerate(plans(regime),1):
        for j in range(n):
            step+=1; q=rng.uniform(.35,.65)
            f=frame(q,context=c,preference=max(0,min(1,rating+rng.uniform(-.015,.015))),stop=stop and j==n-1)
            refs=anchors(q,step) if verified else ()
            x=a.tick(f,refs);y=b.tick(f,refs,episode=ep,end=j==n-1)
            accept_mismatch+=x['accepted']!=y['accepted'];accepted[0]+=x['accepted'];accepted[1]+=y['accepted']
        p=a.predict_preference(c);v=b.predict_preference(c)
        rows.append(dict(episode=ep,context=c,target=target,observed=rating,frames=n,verified=bool(verified),status=y['episode_status'],v6=p,v7=v,
                         v6_error=abs(p['estimate']-target),v7_error=abs(v['estimate']-target)))
    return dict(seed=seed,regime=regime,frames=step,accepted=accepted,accept_mismatch=accept_mismatch,rows=rows)

def main():
    runs=[run(s,r) for r in REGIMES for s in SEEDS];summary={}
    for r in REGIMES:
        group=[x for x in runs if x['regime']==r]
        # compare after the first five stable training episodes, including context changes.
        summary[r]={f'{v}_{metric}':statistics.mean(x['rows'][-1][f'{v}_error'] if metric=='final_error' else statistics.mean(y[f'{v}_error'] for y in x['rows'][5:]) for x in group) for v in ('v6','v7') for metric in ('final_error','post_training_mae')}
        summary[r]['accepted']=[sum(x['accepted'][i] for x in group) for i in range(2)]
    out=dict(scope='General synthetic preference estimation; equal frame and reference inputs; episode boundary metadata only V7 uses; targets and parameters chosen for designed scenarios, not held-out human data.',seeds=SEEDS,frames_per_two_versions=2*sum(x['frames'] for x in runs),accept_mismatch=sum(x['accept_mismatch'] for x in runs),summary=summary,runs=runs)
    Path(__file__).with_name('benchmark_results.json').write_text(json.dumps(out,indent=2));print(json.dumps({k:v for k,v in out.items() if k!='runs'},indent=2))
if __name__=='__main__':main()
