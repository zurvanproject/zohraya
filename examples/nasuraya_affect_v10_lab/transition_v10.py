"""Replayed integration and gain sensitivity, six fresh seeds."""
import argparse,json,random,tempfile
from pathlib import Path
import paths
from research_v10 import Evidence,IndependentReview,V10Workspace
from benchmark_v6 import fit,frame,anchors
SEEDS=(5701,5861,6037,6203,6389,6563)
def phase(seed,noisy):
    r=random.Random(seed); a=V10Workspace(fit(seed));i=0
    histories=[]
    for ep in range(1,13):
        v=.80 if ep<=5 else .50
        if ep>5 and noisy:v+= (.085 if ep%2 else -.085)
        for j in range(4):
            i+=1; q=r.uniform(.38,.60);f=frame(q,preference=v);refs=anchors(q,i)
            ev=Evidence(ep,'quiet',f'e-{ep}',f'pipe-{ep}',ep,'observation' if ep<=7 else 'delayed_review')
            w=IndependentReview(ep,'quiet',ep,f'rr-{ep}',f'other-{ep}',v) if ep>7 else None
            z=a.tick(f,refs,episode=ep,end=j==3,group=f'g-{ep}',evidence=ev,review=w)
            if ep==8 and j==1:
                raw=json.loads(json.dumps(a.checkpoint()))
                b=V10Workspace.restore(raw)
                assert a.checkpoint()==b.checkpoint() and a.meta.summary('quiet')==b.meta.summary('quiet')
                a=b
        histories.append(a.meta.summary('quiet'))
    before=a.meta.summary('quiet')
    # Remove independent measurement support from one historic frame.
    receipt=a.correct(25,(),())
    cp=json.loads(json.dumps(a.checkpoint()))
    b=V10Workspace.restore(cp)
    assert a.meta.summary('quiet')==b.meta.summary('quiet')
    assert not receipt['action_authorized']
    assert a.checkpoint()['core']['inner']['events'][24]['id']==25
    assert len(a.checkpoint()['core']['inner']['events'][24]['revisions'])==2
    return {'seed':seed,'condition':'noisy' if noisy else 'clean','restored_mid_episode':True,
            'post_correction_replay_equal':True,'receipt':receipt,'history':histories,'pre_correction':before,
            'max_gain':max(x['gain'] for x in histories)}
def run(out):
    rows=[]
    for s in SEEDS:
        a,b=phase(s,False),phase(s,True)
        assert a['max_gain']>0 and b['max_gain']<a['max_gain']
        rows.append([a,b])
    out.write_text(json.dumps({'scope':'offline revision replay, gain sensitivity not calibrated likelihood',
                                'seeds':SEEDS,'rows':rows},sort_keys=True,allow_nan=False,indent=2)+'\n')
    print(len(rows),'held-out restore/correction and gain pairs')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,default=Path('transition_v10_results.json'));run(a.parse_args().out)
