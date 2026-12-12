"""Fresh paired scenarios with the exact V9, a metadata ablation and V10."""
import argparse,json,random
from statistics import mean
from pathlib import Path
import paths
from benchmark_v6 import fit,frame,anchors
from research_v10 import Evidence,V10Workspace,IndependentReview
from pleasure_engine import Engine as V9
DEV=(117,243,397)
HELD=(4801,4931,5077,5227,5399,5527)
assert not set(DEV)&set(HELD)
CASES=('known_duplicate_different_wave','independent_same_wave','shared_decoder_similar',
       'paired_short_transient','paired_short_sustained','gradual_change','missing_reference',
       'unknown_origin','unmodeled_common_fault','common_fault_including_review','dependent_review','stop_mid_episode')
WAVE=(.36,.63,.44,.60,.39,.57)
def scenario(case):
    base=[(.8,.8,6,True,'observation')]*5
    s=[(.2,.2,6,True,'delayed_review')]*9
    if case=='paired_short_transient':
        return base+[(.8,.2,2,True,'observation')]*8+[(.8,.8,6,True,'delayed_review')]*6
    if case=='paired_short_sustained':
        return base+[(.2,.2,2,True,'observation')]*8+s
    if case=='gradual_change':
        return base+[(v,v,6,True,'observation' if i<4 else 'delayed_review') for i,v in enumerate((.76,.70,.64,.59,.53,.49,.42,.37,.31,.25,.20,.20))]
    if case=='stop_mid_episode':
        return base+[(.8,.2,6,True,'delayed_review')]*8
    if case=='missing_reference':
        return base+[(.8,.2,6,False,'delayed_review')]*8
    if case in ('known_duplicate_different_wave','shared_decoder_similar','unknown_origin','unmodeled_common_fault','common_fault_including_review','dependent_review'):
        return base+[(.8,r,n,v,k) for _,r,n,v,k in s]
    return base+s

def run(seed,case):
    p=fit(seed); rng=random.Random(seed); baseline=V9(p); trial=V10Workspace(p);ablated=V10Workspace(p);unreviewed=V10Workspace(p,independent_review_required=False)
    tick=0;rows=[];mismatches=0;frames=[];last_ep=len(scenario(case))
    for ep,(target,rating,n,valid,kind) in enumerate(scenario(case),1):
        for j in range(n):
            tick+=1
            q=rng.uniform(.36,.63)
            if ep>5 and case in ('independent_same_wave','shared_decoder_similar'):
                q=WAVE[j]+rng.uniform(-.001,.001)
            f=frame(q,preference=max(0.,min(1.,rating+rng.uniform(-.015,.015))),stop=case=='stop_mid_episode' and ep>5 and j==2)
            refs=anchors(q,tick) if valid else ();g=f'origin_{ep}'
            raw=f'raw-{ep}';pipe=f'pipeline-{ep}'
            if ep>5 and case=='known_duplicate_different_wave':raw='raw-6'
            if ep>5 and case=='shared_decoder_similar':pipe='shared'
            if ep>5 and case=='unknown_origin':raw=None
            a=Evidence(ep,f.context,raw,pipe,ep,kind)
            b=baseline.tick(f,refs,episode=ep,end=j==n-1,group=g)
            review_value=(.8 if case=='unmodeled_common_fault' else rating)
            rk=(pipe if case=='dependent_review' else f'review-pipeline-{ep}')
            review=IndependentReview(ep,f.context,ep,f'review-raw-{ep}',rk,review_value) if kind=='delayed_review' and ep>5 else None
            t=trial.tick(f,refs,episode=ep,end=j==n-1,group=g,evidence=a,review=review)
            unr=unreviewed.tick(f,refs,episode=ep,end=j==n-1,group=g,evidence=a)
            abl=ablated.tick(f,refs,episode=ep,end=j==n-1,group=g,evidence=Evidence(ep,f.context,raw,pipe,ep,'observation'))
            mismatches+=b!=t['v9'] or b!=abl['v9'] or b!=unr['v9']
            frames.append((f.preference,len(refs),f.stop,f.signals[0].quality))
            assert not b['action_authorized'] and not t['action_authorized']
        rows.append(dict(ep=ep,target=target,observed=rating,
            v9=b['stable_preference']['estimate'],v9_status=b['episode_status'],
            v10=t['v10']['estimate'],v10_status=t['v10']['status'],
            v10_no_delayed_review=abl['v10']['estimate'],v10_label_only=unr['v10']['estimate'],hypotheses=t['v10']['hypotheses']))
    assert not mismatches and baseline.core.checkpoint()==trial.v9.core.checkpoint()
    return dict(seed=seed,case=case,frames=tick,accepted_core_mismatch=mismatches,rows=rows,
        paired_prefix=frames[:5*6+8*2] if case.startswith('paired_short') else None,
        first_detect={k:next((z['ep'] for z in rows[5:] if z[k]<.45),None) for k in ('v9','v10','v10_no_delayed_review','v10_label_only')},
        final_error={k:abs(rows[-1]['target']-rows[-1][k]) for k in ('v9','v10','v10_no_delayed_review','v10_label_only')})
def build(path):
    data={'scope':'synthetic, matched V9/V10 core inputs, V10 metadata ablation',
          'development_seeds':DEV,'holdout_seeds':HELD,'rounds':{}}
    for cohort,seeds in [('dev',DEV),('held',HELD)]:
        rows={c:[] for c in CASES}
        for seed in seeds:
            p={c:run(seed,c) for c in CASES}
            a=p['paired_short_transient'];b=p['paired_short_sustained']
            assert a['paired_prefix']==b['paired_prefix']
            assert [x['v10'] for x in a['rows'][:13]]==[x['v10'] for x in b['rows'][:13]]
            assert min(z['v10'] for z in a['rows'][5:13])>.68
            assert b['first_detect']['v10'] is not None
            for c in ('known_duplicate_different_wave','shared_decoder_similar','missing_reference','unknown_origin','unmodeled_common_fault','dependent_review','stop_mid_episode'):
                assert p[c]['first_detect']['v10'] is None
            for c in ('independent_same_wave','gradual_change','common_fault_including_review'):
                assert p[c]['first_detect']['v10'] is not None
            for c in CASES:rows[c].append(p[c])
        data['rounds'][cohort]={c:{'rows':r,'final_mae':{k:mean(q['final_error'][k] for q in r) for k in r[0]['final_error']},
                        'detected':{k:sum(q['first_detect'][k] is not None for q in r) for k in r[0]['first_detect']}}
                       for c,r in rows.items()}
    path.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)+'\n')
    print({k:{'detected':v['detected'],'final_mae':{u:round(z,3) for u,z in v['final_mae'].items()}} for k,v in data['rounds']['held'].items()})
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,default=Path('benchmark_v10_results.json'));build(a.parse_args().out)
