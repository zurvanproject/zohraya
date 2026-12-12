"""Generate compact public artifacts. Only synthetic benchmark summaries."""
import csv,json
from pathlib import Path
from statistics import median
b=json.loads(Path('benchmark_v10_results.json').read_text())
i=json.loads(Path('integration_v10_results.json').read_text())
t=json.loads(Path('transition_v10_results.json').read_text())
before=json.loads(Path('DEVELOPMENT_WITNESS.json').read_text())
out={'baseline':'4ed4d9e1fb23549e8565efe84eb79f2b19f17745','development':b['development_seeds'],
     'heldout':b['holdout_seeds'],'scope':'fully synthetic, no authority or subjective claim',
     'cases':{},'v9_baseline_rerun':{'unittest_methods':63,'atlas_three_rebuilds_identical':True},
     'native':{k:i[k] for k in ('scope','seeds','cases','jiuwen_native','memory_backend')},
     'continuity_and_gain':{'seeds':t['seeds'],'pairs':len(t['rows']),
       'median_clean_gain':median(p[0]['max_gain'] for p in t['rows']),
       'median_noisy_gain':median(p[1]['max_gain'] for p in t['rows'])},
     'published_metrics':['detection below .45','final absolute error','delay in episodes','scope partition','native action execution always false']}
with Path('paired_scores.csv').open('w',newline='') as f:
    fields=('case','seed','model','first_detection_episode','final_absolute_error','frames','core_mismatch')
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
    for c,r in b['rounds']['held'].items():
        out['cases'][c]={k:r[k] for k in ('final_mae','detected')}
        out['cases'][c]['first_detection_episodes']={k:[a['first_detect'][k] for a in r['rows']] for k in r['detected']}
        for a in r['rows']:
            for k,err in a['final_error'].items():
                w.writerow(dict(case=c,seed=a['seed'],model=k,first_detection_episode=a['first_detect'][k],
                                final_absolute_error=err,frames=a['frames'],core_mismatch=a['accepted_core_mismatch']))
out['native']['total_runs']=len(i['runs'])
out['native']['physical_owner_is_fixture']=True
out['native']['counts_per_condition']={c:sum(z['case']==c for z in i['runs']) for c in i['cases']}
out['earlier_iteration_before_review']=before
for f,k in [('jiuwen_v10_results.json','sdk_run'),('jiuwen_recovery_results.json','sdk_cold_recovery')]:
    p=Path(f)
    if p.exists():
        native=json.loads(p.read_text())
        out['native'][k]={a:v for a,v in native.items() if a!='rows'}
Path('V10_RESULTS_SUMMARY.json').write_text(json.dumps(out,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)+'\n')
