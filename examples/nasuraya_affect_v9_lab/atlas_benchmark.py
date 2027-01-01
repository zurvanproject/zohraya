#!/usr/bin/env python3
"""Deterministic retrieval/structural evaluation on the pinned atlas, not scenario execution."""
import argparse, json, tempfile, hashlib, random
from pathlib import Path
from semantic_index import ROOT, BLOB, load_atlas, build, connect, get, related, search, stats
# Anchors specified by cycle 496, not a fully judged relevance set.
CYCLE_GOLD={'T08':{'C11'},'T02':{'C04'},'T06':{'C08'}}
# Additional hand-judged narrow target queries; not an independent evaluator.
# Freeze this file before running. Some records may be relevant beyond the listed targets.
EXTRA_GOLD={'T01':{'C08'},'T04':{'C02','C08'},'T05':{'C07','C04'},'T12':{'C05','C06','C04'}}
# Distinct tests of explicit content and normalisation; targets are anchors, not full rankings.
TEXT_QUERIES=[('سه نگاه','conflict','C11'),('حق حذف و اصلاح','conflict','C08'),('فرمول اعتبار شايستگي','conflict','C05'),('توکل و محدودیت محاسبه','conflict','C07'),('شاهد تمایزبخش','relation','R029'),('لاگ همان اجرا','relation','R039'),('ادب قدرت','wisdom','W054'),('باغبان معنا','wisdom','W070'),('گربه آلیسی','wisdom','W023'),('W۰۷۷','wisdom','W077'),('سیم‌کارت روح و کالبد','concept','Z04'),('پِرکا و امانت','scenario','T06'),('تداوم پس از بازیابی','scenario','T11'),('Z۱۸','concept','Z18')]
# Nonliteral probes (no trained embedding); failures reported, not tuned away.
PARAPHRASES=[('اجازه مستقل از منفعت','conflict','C04'),('محرمانگی و پاک کردن خاطره','conflict','C08'),('شناخت جایگزین و شاهد افتراقی','conflict','C11'),('فروتنی در برابر حد محاسبه','conflict','C07'),('خودداری از استفاده از قدرت','wisdom','W054'),('انسان پرورش دهنده معنا','wisdom','W070')]

def metric(found,gold):
    n=len(found&gold);p=n/len(found) if found else 0;r=n/len(gold) if gold else 0
    return {'tp':n,'fp_or_unjudged':len(found-gold),'fn':len(gold-found),'precision':p,'recall':r,'f1':2*p*r/(p+r) if p+r else 0}
def aggregate(rows):
    tp=sum(r['tp'] for r in rows);fp=sum(r['fp_or_unjudged'] for r in rows);fn=sum(r['fn'] for r in rows);p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
    return {'tp':tp,'fp_or_unjudged':fp,'fn':fn,'precision':p,'recall':r,'f1':2*p*r/(p+r) if p+r else 0}
def one(con,a,seed):
    z={r['id']:r for r in a['concepts']};c={r['id']:r for r in a['conflicts']};t={r['id']:r for r in a['test_scenarios']};w={r['id']:r for r in a['wisdoms']};rel={r['id']:r for r in a['relations']}
    randomizer=random.Random(seed); ids=list(z); randomizer.shuffle(ids)
    results={'stats':stats(con),'scope':'retrieval only; no scenario execution'}
    cr={}
    for i,g in {**CYCLE_GOLD,**EXTRA_GOLD}.items():
        src=set().union(*(set(z[j]['source_ids']) for j in t[i]['concept_ids']))
        methods={'all_sources':{k for k,v in c.items() if set(v['source_ids'])<=src},'any_source':{k for k,v in c.items() if set(v['source_ids'])&src},'semantic_sidecar':{e['dst'] for e in related(con,i,'scenario_conflict','out')}}
        cr[i]={'targets':sorted(g),'methods':{k:{'ids':sorted(v),**metric(v,g)} for k,v in methods.items()}}
    results['conflict_scenario']=cr
    results['cycle496_micro']={m:aggregate([cr[i]['methods'][m] for i in CYCLE_GOLD]) for m in ['all_sources','any_source','semantic_sidecar']}
    results['extra_anchor_micro']={m:aggregate([cr[i]['methods'][m] for i in EXTRA_GOLD]) for m in ['all_sources','any_source','semantic_sidecar']}
    # Conflict concept lookup: check every candidate edge in both directions, payload and provenance.
    links=con.execute("SELECT id,src,dst FROM edges WHERE kind='conflict_concept'").fetchall();sc=con.execute("SELECT id,src,dst FROM edges WHERE kind='scenario_conflict'").fetchall();count=0
    for e in list(links)+list(sc):
        for anchor,dr in ((e['src'],'outgoing'),(e['dst'],'incoming')):
            found=[v for v in related(con,anchor) if v['id']==e['id']];assert len(found)==1 and found[0]['traversal']==dr and found[0]['src']==e['src'] and found[0]['dst']==e['dst'];assert found[0]['record']['status']=='candidate_unreviewed' and found[0]['provenance']=='sidecar_proposed';count+=1
    for i,v in c.items():assert get(con,i)['record']==v
    for i,v in t.items():assert get(con,i)['record']==v and v['status']=='proposed_not_executed'
    results['candidate_roundtrips']={'concept_links':len(links),'scenario_links':len(sc),'checks':count,'passed':count,'conflict_payloads_preserved':len(c),'scenario_payloads_preserved':len(t)}
    # Concept-to-conflict baseline uses the proposed mappings as structural targets only.
    cm={}
    for i in sorted(z):
        src=set(z[i]['source_ids']);gold={e['src'] for e in related(con,i,'conflict_concept','in')}
        methods={'all_sources':{k for k,v in c.items() if set(v['source_ids'])<=src},'any_source':{k for k,v in c.items() if set(v['source_ids'])&src},'semantic_sidecar':gold}
        cm[i]={k:metric(v,gold) for k,v in methods.items()}
    results['conflict_concept']={'reference':'proposed sidecar mappings; structural comparison, not independent gold','per_concept':cm,'micro':{m:aggregate([v[m] for v in cm.values()]) for m in ('all_sources','any_source','semantic_sidecar')},'conflicts_without_direct_scenario':[i for i in sorted(c) if not related(con,i,'scenario_conflict','in')]}
    # Relation retrieval by incident concept versus single-source relation filter.
    # The source baseline cannot distinguish endpoint or orientation; only correct incidence is scored.
    rmetrics={'source_filter':[],'semantic_sidecar':[]}; rm={};count=0
    for i in ids:
        gold={k for k,v in rel.items() if i in (v['from'],v['to'])}; src=set(z[i]['source_ids']);base={k for k,v in rel.items() if v['source_id'] in src};got=related(con,i,'relation'); found={e['id'] for e in got}
        for e in got:
            v=rel[e['id']];assert e['record']==v and e['src']==v['from'] and e['dst']==v['to'] and e['predicate']==v['type'];assert e['traversal']==('outgoing' if i==v['from'] else 'incoming');count+=1
        assert {e['id'] for e in related(con,i,'relation','in')}=={k for k,v in rel.items() if v['to']==i};assert {e['id'] for e in related(con,i,'relation','out')}=={k for k,v in rel.items() if v['from']==i}
        rm[i]={'source_filter':metric(base,gold),'semantic_sidecar':metric(found,gold)}
        for m in rmetrics:rmetrics[m].append(rm[i][m])
    results['relations']={'per_concept':rm,'micro':{m:aggregate(v) for m,v in rmetrics.items()},'orientation_checks':count,'orientation_passed':count,'r039':{'from_z22':next(e for e in related(con,'Z22','relation') if e['id']=='R039'),'from_z21':next(e for e in related(con,'Z21','relation') if e['id']=='R039')}}
    assert count==84
    # Wisdom membership and original source line/revision preservation.
    # All wisdoms cite README, so source family filtering gives all 77 or none.
    wm={};pairs=0
    for i in ids:
        gold={k for k,v in w.items() if i in v['concept_ids']};base=set(w) if 'WISDOM' in z[i]['source_ids'] else set();got={e['src'] for e in related(con,i,'concept_mapping','in') if e['other']['kind']=='wisdom'}
        assert got==gold
        wm[i]={'source_filter':metric(base,gold),'semantic_sidecar':metric(got,gold)}
        for k in gold:
            assert get(con,k)['record']==w[k];assert any(e['dst']==i for e in related(con,k,'concept_mapping','out'));pairs+=1
    for k,v in w.items():assert get(con,k)['record']==v
    results['wisdoms']={'per_concept':wm,'micro':{m:aggregate([v[m] for v in wm.values()]) for m in ('source_filter','semantic_sidecar')},'mapping_pairs':pairs,'wisdom_payloads_preserved':len(w),'unmapped_concepts':[i for i in sorted(z) if not any(i in v['concept_ids'] for v in w.values())]}
    # Structural gold for concept memberships is atlas annotation fidelity, not independent semantic quality.
    def texts(qs):
        out=[]
        for q,k,g in qs:
            hits=search(con,q,k,5);rank=next((i+1 for i,h in enumerate(hits) if h['id']==g),None);out.append({'query':q,'kind':k,'target':g,'rank_at_5':rank,'top5':[h['id'] for h in hits]})
        return {'cases':out,'hit_at_1':sum(x['rank_at_5']==1 for x in out),'hit_at_5':sum(x['rank_at_5'] is not None for x in out),'count':len(out),'mrr_at_5':sum(1/x['rank_at_5'] for x in out if x['rank_at_5'])/len(out)}
    results['text_search']=texts(TEXT_QUERIES);results['paraphrase_probes']=texts(PARAPHRASES)
    # Same-source collision groups, exact duplicate source signatures.
    buckets={}
    for i,v in c.items():buckets.setdefault(tuple(sorted(v['source_ids'])),[]).append(i)
    results['same_source_conflicts']=[{'sources':list(k),'ids':v} for k,v in buckets.items() if len(v)>1]
    results['no_fabrication_checks']={'unknown_query_empty':not search(con,'zzzzzzqwerty不存在'), 'unknown_id_rejected':False, 'all_conflicts_unchanged':True,'all_scenarios_unexecuted':True}
    try:get(con,'C99')
    except KeyError:results['no_fabrication_checks']['unknown_id_rejected']=True
    assert all(results['no_fabrication_checks'].values())
    return results

def main():
    p=argparse.ArgumentParser();p.add_argument('--atlas',type=Path,default=ROOT/'atlas_snapshot.json');p.add_argument('--out',type=Path,default=ROOT/'benchmark_results.json');args=p.parse_args();a=load_atlas(args.atlas)
    before=hashlib.sha256(args.atlas.read_bytes()).hexdigest(); runs=[]
    with tempfile.TemporaryDirectory() as d:
        for seed in (496,497,498):
            db=Path(d)/f'{seed}.sqlite';build(args.atlas,db)
            with connect(db) as con:r=one(con,a,seed)
            runs.append(r)
        # Negative control: reject a modified original, refuse overwrite of existing DB or atlas.
        bad=Path(d)/'bad.json';bad.write_bytes(args.atlas.read_bytes()+b' '); negatives={}
        for label,ap,dp in [('modified_atlas',bad,Path(d)/'reject.sqlite'),('overwrite_db',args.atlas,db),('overwrite_atlas',args.atlas,args.atlas)]:
            try:build(ap,dp);negatives[label]=False
            except (ValueError,FileExistsError):negatives[label]=True
        assert all(negatives.values())
    assert runs[0]==runs[1]==runs[2];after=hashlib.sha256(args.atlas.read_bytes()).hexdigest();assert before==after
    output={'atlas_blob':BLOB,'sha256_before':before,'sha256_after':after,'rebuilds':3,'query_order_seeds':[496,497,498],'identical_results':True,'negative_controls':negatives,'metrics':runs[0], 'limits':['Cycle anchors are narrow targets, not fully judged candidate sets; precision is target precision, not exhaustive relevance.','Additional anchors and sidecar authored in same session, no independent human evaluator.','Wisdom and relation tests compare with original annotations: structural fidelity, not independent semantic validation.','Search is lexical/curated graph expansion, no neural embeddings.','All 12 atlas behavioral scenarios remain proposed_not_executed.']}
    if args.out.resolve()==args.atlas.resolve():raise ValueError('Refusing to overwrite atlas')
    args.out.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:output[k] for k in ('atlas_blob','rebuilds','identical_results','negative_controls')},ensure_ascii=False,indent=2));print(json.dumps({k:runs[0][k] for k in ('cycle496_micro','extra_anchor_micro','candidate_roundtrips','text_search','paraphrase_probes')},ensure_ascii=False,indent=2));print('relation micro',runs[0]['relations']['micro']);print('wisdom micro',runs[0]['wisdoms']['micro']);print('wisdom unmapped',runs[0]['wisdoms']['unmapped_concepts'])
if __name__=='__main__':main()
