"""Actual native modules, synthetic owner, scoped local memory contract."""
import argparse,hashlib,json,random,tempfile,unittest
from dataclasses import replace
from pathlib import Path
import paths
from benchmark_v6 import frame,anchors,fit
from research_v10 import Evidence,V10Workspace
from memory_contract import Card,LocalContract,Scope,probe_native
from native_sidecars import owner,synthetic_realized,cognitive,cognition_card,decision_probe,DT
from interoception_v07 import SensoryRoutes
from cognitive_workspace_v07 import EnvironmentBrain
from semantic_index import build as build_atlas
from research_integration import documentary_context
SEEDS=(3011,3229,3491,3803,4001,4231)
CASES=('healthy','stopped','stale','missing','broadcast_off','decision_veto','invalid_routes')

def check(row,expected):
    if row!=expected:raise AssertionError((row,expected))

def integrate(root,seed,case,native=None):
    p=owner(); routes=SensoryRoutes(p); brain=EnvironmentBrain(broadcast=case!='broadcast_off')
    w=V10Workspace(fit(seed)); memory=LocalContract(root/'v10-memory.sqlite'); actor=Scope(f'alice-{seed}',case.replace('_','-'))
    other=Scope(f'bob-{seed}',actor.session)
    rng=random.Random(seed); readings=[]
    step=0
    for ep in range(1,7):
        for j in range(3):
            step+=1;t=step*DT;q=rng.uniform(.36,.60)
            blocked=case=='stopped' and ep==6
            f_owner=synthetic_realized(p,t,q,blocked)
            r=routes.observe(f_owner,p)
            b=cognitive(brain,t,step,blocked)
            d=decision_probe(blocked or case=='decision_veto' and ep==6)
            consume=None if case=='missing' and ep==6 else dict(r)
            if case=='invalid_routes' and ep==6:consume.pop('ascending_route_proxies')
            if case=='stale' and ep==6:consume['sampled_at_s']=t-DT
            card=cognition_card(b,consume,d)
            expected=(not blocked and not (ep==6 and case in ('stale','missing','decision_veto','invalid_routes')) and case!='broadcast_off')
            check(card['visible'],expected)
            check(card['action_authorized'],False)
            if blocked: check(d['selected_action'],None)
            f=frame(q,preference=.76,authorized=expected,stop=blocked)
            z=w.tick(f,anchors(q,step) if expected else (),episode=ep,end=j==2,group=f'e-{ep}',
                     evidence=Evidence(ep,f.context,f'raw{ep}',f'pipe{ep}',ep))
            check(z['action_authorized'],False)
            if not expected: check(z['v9']['accepted'],False)
            else: check(z['v9']['accepted'],True)
            if j==2:
                if expected:
                    k=z['v10']['status']
                    kind=k if k in ('prior_established','stable_update') else 'provisional'
                    c=Card(ep,1,f.context,kind)
                    check(memory.append(actor,actor,c),'stored')
                    check(memory.append(actor,actor,c),'duplicate_idempotent')
                    if native is not None:
                        check(native.append(actor,actor,c),'stored')
                        check(native.latest(actor,actor,ep),c.data())
                        check(native.latest(other,other,ep),None)
                readings.append({'episode':ep,'native_sensor_count':routes.frames,
                                 'actual_packet_count':len(b['packet']),'visible':card['visible'],
                                 'learning_status':z['v10']['status'],'accepted':z['v9']['accepted'],
                                 'native_selected':d['selected_action'],'authorization':False})
            if step==9:
                sc=routes.checkpoint();bc=brain.checkpoint()
                s_restored=SensoryRoutes.restore(sc,p);b_restored=EnvironmentBrain.restore(bc)
                check(s_restored.view(),routes.view())
                check(b_restored.checkpoint(),bc)
                routes=s_restored;brain=b_restored
    restored=LocalContract(root/'v10-memory.sqlite')
    if restored.recall(actor,actor):
        check(restored.append(actor,actor,Card(1,2,'neutral','documentary')),'stored')
        row=restored.recall(actor,actor)[0]
        check((row['event'],row['revision'],row['label'],row['authority']),(1,2,'neutral',False))
        if native is not None:
            corrected=Card(1,2,'neutral','documentary')
            check(native.append(actor,actor,corrected),'stored')
            check(native.latest(actor,actor,1),corrected.data())
            check([x['revision'] for x in native.versions(actor,actor,1)],[1,2])
            check(native.latest(other,other,1),None)
    check(restored.recall(other,other),[])
    try:restored.recall(other,actor)
    except ValueError:pass
    else:raise AssertionError('foreign scope permitted')
    return dict(seed=seed,case=case,readings=readings,
                scoped_memory_restored=bool(restored.recall(actor,actor)),
                native_sensor_ticks=routes.frames,native_workspace_ticks=brain.total_ticks,
                native_jiuwen_used=native is not None,
                authority=False)

def atlas_trial(path):
    # Using V9's actual pinned JSON-to-SQLite implementation.
    build_atlas(paths.ATLAS,path)
    w=documentary_context(path)
    return dict(hash=w['db_sha256'],blob=w['blob'],relations=[x for x in w['records'] if x.startswith('R')],
                proposal=w['t08_candidate']['status'])

class Checks(unittest.TestCase):
    def test_scopes_and_natives(self):
        for s in SEEDS[:3]:
            for c in CASES:
                with self.subTest(seed=s,case=c),tempfile.TemporaryDirectory() as d:
                    integrate(Path(d),s,c)
    def test_pinned_atlas(self):
        hashes=set()
        for _ in range(3):
            with tempfile.TemporaryDirectory() as d:
                a=atlas_trial(Path(d)/'atlas.sqlite');hashes.add(a['hash'])
                check(a['blob'],'1351da7030d4e14245772d09aaf28d4e530b50af')
        check(len(hashes),1)
    def test_scope_and_revision(self):
        with tempfile.TemporaryDirectory() as d:
            m=LocalContract(Path(d)/'memory.sqlite');a=Scope('alice','day');b=Scope('alice','other')
            check(m.append(a,a,Card(1,1,'active','provisional')),'stored')
            with self.assertRaises(ValueError):m.append(a,b,Card(1,2,'quiet','provisional'))
            with self.assertRaises(ValueError):m.append(a,a,Card(1,3,'quiet','provisional'))
            check(m.recall(b,b),[])

def full(out,sdk):
    test=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    if not test.wasSuccessful():raise SystemExit(1)
    rows=[]
    for seed in SEEDS:
        for case in CASES:
            with tempfile.TemporaryDirectory() as d:rows.append(integrate(Path(d),seed,case))
    out.write_text(json.dumps({'scope':'offline; real pinned native modules, synthetic V06 owner',
        'seeds':SEEDS,'cases':CASES,'runs':rows,
        'jiuwen_native':probe_native() if sdk else {'status':'not_requested'},
        'memory_backend':LocalContract.backend},ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)+'\n')
    print(len(rows),'native integration scenario runs; no action executed.')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,default=Path('integration_v10_results.json'))
    a.add_argument('--native-sdk-probe',action='store_true');z=a.parse_args();full(z.out,z.native_sdk_probe)
