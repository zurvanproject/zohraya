"""Matched observations, V8 vs V8 conservative vs V9. No human data.
Known targets only for scoring; engine receives same frames and declared groups.
New regimes are designed stress tests, not externally held-out evaluation.
"""
import json, random, statistics as st
from pathlib import Path
from benchmark_v6 import fit,frame,anchors,SEEDS
from benchmark_v8 import REGIMES as OLD, plans as old_plans, origin
from baseline_v8 import Engine as V8
from pleasure_engine import Engine as V9

NEW=('near_copy_unique_labels','genuine_repeat_pattern','copy_after_window','unstable_episode','independent_short_matched_temporary','independent_short_matched_change','noisy_drift','within_episode_forecast')
REGIMES=OLD+NEW
MODELS=('v8','v8_conservative','v9')
BENCHMARK_SEEDS=(*SEEDS,419,523,631)

def plans(regime):
    if regime in OLD:return old_plans(regime)
    base=[('quiet',.8,.8,1,6,False)]*5
    if regime in ('near_copy_unique_labels','genuine_repeat_pattern'):
        return base+[('quiet',.8 if regime=='near_copy_unique_labels' else .2,.2,1,6,False)]*6
    if regime=='copy_after_window':
        # Single rare excursion, then 21 stable episodes before repeated waveform.
        return base+[('quiet',.8,.2,1,6,False)]+[('quiet',.8,.8,1,6,False)]*21+[('quiet',.8,.2,1,6,False)]
    if regime=='unstable_episode':return base+[('quiet',.8,.2,1,6,False)]*6
    if regime.startswith('independent_short_matched_'):
        return base+[('quiet',.8 if regime.endswith('temporary') else .2,.2,1,2,False)]*8
    if regime=='noisy_drift':return base+[('quiet',p,p+noise,1,6,False) for p,noise in zip([.75,.7,.65,.6,.55,.5,.45,.4,.35,.3,.25,.2],[.07,-.10,.08,-.06,.08,-.10,.06,-.07,.08,-.06,.04,-.05])]
    if regime=='within_episode_forecast':return base+[('quiet',.8,p,1,12,False) for p in (.2,.75,.3,.8,.25,.75)]
    raise ValueError(regime)


def run(seed,regime):
    rng=random.Random(seed+81000);p=fit(seed)
    engines={'v8':V8(p),'v8_conservative':V8(p,short_policy='conservative'),'v9':V9(p)}
    step=0;rows=[];mismatches=0;accepted={k:0 for k in MODELS};forecast={k:[] for k in (*MODELS,'v9_stable_only')}
    core_mismatch=0
    copy_wave=(.37,.59,.42,.63,.45,.53)
    for ep,(c,target,rating,verified,n,stop) in enumerate(plans(regime),1):
        for j in range(n):
            step+=1;q=rng.uniform(.35,.65)
            if ((regime in ('near_copy_unique_labels','genuine_repeat_pattern') and ep>5) or
                (regime=='copy_after_window' and ep in (6,28))):q=copy_wave[j]+rng.uniform(-.002,.002)
            obs=rating
            if regime=='unstable_episode' and ep>5:obs=.02 if j<3 else .38
            obs=max(0.,min(1.,obs+rng.uniform(-.015,.015)))
            f=frame(q,context=c,preference=obs,stop=stop and j==n-1)
            refs=anchors(q,step) if verified else ()
            g=origin(regime,ep) if regime in OLD else f'origin_{ep}'
            predictions={k:e.predict_preference(c)['estimate'] for k,e in engines.items()}
            results={k:e.tick(f,refs,episode=ep,end=j==n-1,group=g) for k,e in engines.items()}
            mismatches+=len({r['accepted'] for r in results.values()})!=1
            core_mismatch+=any(engines[k].core.checkpoint()!=engines['v8'].core.checkpoint() for k in MODELS)
            assert all(not r['action_authorized'] and not r['subjective_claim'] for r in results.values())
            for k,r in results.items():accepted[k]+=r['accepted']
            if ep>5 and j>=2 and all(r['accepted'] and r['reference_status']=='verified_quorum' for r in results.values()):
                predictions['v9_stable_only']=predictions['v9']
                predictions['v9']=results['v9']['rating_forecast_before']['estimate']
                for k,v in predictions.items():forecast[k].append(abs(v-obs))
        row=dict(episode=ep,context=c,target=target,observed=rating,group=g,frames=n)
        for k,e in engines.items():
            p=e.predict_preference(c);row[k]=p;row[k+'_error']=abs(p['estimate']-target);row[k+'_status']=results[k]['episode_status']
        row['match']=results['v9']['dependency_match'];rows.append(row)
    return dict(seed=seed,regime=regime,frames=step,accepted=accepted,accept_mismatch=mismatches,core_mismatch=core_mismatch,rows=rows,forecast=forecast)


def main():
    runs=[run(s,r) for r in REGIMES for s in BENCHMARK_SEEDS];summary={}
    for r in REGIMES:
        group=[x for x in runs if x['regime']==r]
        d={k:{'final_error':st.mean(x['rows'][-1][k+'_error'] for x in group),
              'post_training_mae':st.mean(st.mean(y[k+'_error'] for y in x['rows'][5:]) for x in group),
              'forecast_mae':st.mean(a for x in group for a in x['forecast'][k]) if any(x['forecast'][k] for x in group) else None,
              'accepted':sum(x['accepted'][k] for x in group)} for k in MODELS}
        d['v9_stable_only_forecast_mae']=st.mean(a for x in group for a in x['forecast']['v9_stable_only']) if any(x['forecast']['v9_stable_only'] for x in group) else None
        d['suspected_dependency']=sum(y['v9_status']=='suspected_trace_dependency' for x in group for y in x['rows'])
        d['unstable_discard']=sum(y['v9_status']=='discarded_unstable_episode' for x in group for y in x['rows']);summary[r]=d
    out=dict(scope=__doc__,seeds=BENCHMARK_SEEDS,development_seeds=SEEDS,additional_seeds=BENCHMARK_SEEDS[3:],frame_presentations=len(MODELS)*sum(x['frames'] for x in runs),accept_mismatch=sum(x['accept_mismatch'] for x in runs),core_mismatch=sum(x['core_mismatch'] for x in runs),summary=summary,runs=runs)
    Path(__file__).with_name('benchmark_results.json').write_text(json.dumps(out,indent=2,allow_nan=False));print(json.dumps({k:v for k,v in out.items() if k!='runs'},indent=2))
if __name__=='__main__':main()
