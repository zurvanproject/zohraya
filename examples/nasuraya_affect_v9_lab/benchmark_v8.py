"""Synthetic matched observations, V7 and V8. V8 additionally uses declared origin metadata.
V8-unique is the ablation where every episode is declared independent, including correlated ones.
"""
import json, random, statistics
from pathlib import Path
from baseline_v7 import Engine as V7
from baseline_v8 import Engine as V8
from benchmark_v6 import fit, frame, anchors, SEEDS
from benchmark_v7 import REGIMES as OLD_REGIMES, plans as old_plans
REGIMES=OLD_REGIMES+('unknown_origin','unrecognized_correlation','noisy_stable','alternating_outliers','moderate_outlier','long_short_outliers')
MODELS=('v7','v8','v8_conservative','v8_unique')

def plans(regime):
    base=[('quiet',.8,.8,1,6,False)]*5
    if regime in OLD_REGIMES:return old_plans(regime)
    if regime in ('unknown_origin','unrecognized_correlation'):return base+[('quiet',.8,.1,1,6,False)]*6
    if regime=='noisy_stable':return base+[('quiet',.8,p,1,6,False) for p in (.67,.93,.72,.89,.76,.83,.68,.92,.79,.81)]
    if regime=='alternating_outliers':return base+[('quiet',.8,p,1,6,False) for p in (.1,.8,.2,.8,.15,.8)]
    if regime=='long_short_outliers':return base+[('quiet',.8,.2,1,2,False)]*8
    if regime=='moderate_outlier':return base+[('quiet',.8,.62,1,6,False)]
    raise ValueError(regime)

def origin(regime,ep):
    if ep>5 and regime=='correlated_episode_labels':return 'same_origin'
    if ep>5 and regime=='unknown_origin':return None
    return f'origin_{ep}'

def run(seed,regime):
    rng=random.Random(seed+70000);p=fit(seed);eng={'v7':V7(p),'v8':V8(p),'v8_conservative':V8(p,short_policy='conservative'),'v8_unique':V8(p)}
    step=0;rows=[];mismatches=0;accepted={k:0 for k in MODELS}
    for ep,(c,target,rating,verified,n,stop) in enumerate(plans(regime),1):
        for j in range(n):
            step+=1;q=rng.uniform(.35,.65)
            f=frame(q,context=c,preference=max(0,min(1,rating+rng.uniform(-.015,.015))),stop=stop and j==n-1)
            refs=anchors(q,step) if verified else ()
            results={k:e.tick(f,refs,episode=ep,end=j==n-1,**({} if k=='v7' else {'group':origin(regime,ep) if k!='v8_unique' else f'episode_{ep}'})) for k,e in eng.items()}
            mismatches+=len({r['accepted'] for r in results.values()})!=1
            for k,r in results.items():accepted[k]+=r['accepted']
        row=dict(episode=ep,context=c,target=target,observed=rating,group=origin(regime,ep),frames=n)
        for k,e in eng.items():
            p=e.predict_preference(c);row[k]=p;row[k+'_error']=abs(p['estimate']-target);row[k+'_status']=results[k]['episode_status']
        rows.append(row)
    return dict(seed=seed,regime=regime,frames=step,accepted=accepted,accept_mismatch=mismatches,rows=rows)

def main():
    runs=[run(s,r) for r in REGIMES for s in SEEDS];summary={}
    for r in REGIMES:
        group=[x for x in runs if x['regime']==r]
        summary[r]={f'{v}_{metric}':statistics.mean(x['rows'][-1][f'{v}_error'] if metric=='final_error' else statistics.mean(y[f'{v}_error'] for y in x['rows'][5:]) for x in group) for v in MODELS for metric in ('final_error','post_training_mae')}
        summary[r]['accepted']={v:sum(x['accepted'][v] for x in group) for v in MODELS}
    out=dict(scope='General synthetic ratings. Same frames and sensory references; V8 adds harness-declared origin, ablation assigns unique labels. No inference of real independence or preference. Designed scenarios, not held-out human data.',seeds=SEEDS,frame_presentations=len(MODELS)*sum(x['frames'] for x in runs),accept_mismatch=sum(x['accept_mismatch'] for x in runs),summary=summary,runs=runs)
    Path(__file__).with_name('benchmark_results.json').write_text(json.dumps(out,indent=2));print(json.dumps({k:v for k,v in out.items() if k!='runs'},indent=2))
if __name__=='__main__':main()
