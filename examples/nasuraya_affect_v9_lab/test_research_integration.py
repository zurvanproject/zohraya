import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from benchmark_v6 import fit, frame, anchors, SEEDS
from pleasure_engine import Engine
from semantic_index import build, BLOB
from research_integration import LabWorkspace, documentary_context

ROOT=Path(__file__).resolve().parent
ATLAS=ROOT/'atlas_snapshot.json'
if not ATLAS.exists():
    ATLAS=ROOT.parent.parent/'docs'/'NASURAYA_ZURVANISM_SEMANTIC_ATLAS_V1_1.json'

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Path(self.temp.name)/'atlas.sqlite'
        build(ATLAS,self.db)
        self.before=hashlib.sha256(self.db.read_bytes()).hexdigest()
    def tearDown(self):
        self.assertEqual(self.before,hashlib.sha256(self.db.read_bytes()).hexdigest())
        self.temp.cleanup()
    def test_documentary_context(self):
        for seed in SEEDS:
            d=documentary_context(self.db)
            self.assertEqual(d['blob'],BLOB)
            self.assertEqual(d['records']['R032']['status'],'proposed_mapping')
            self.assertEqual(d['t08_candidate']['status'],'candidate_unreviewed')
    def test_matched_engine_and_boundary(self):
        for seed in SEEDS:
            a=Engine(fit(seed)); b=LabWorkspace(Engine(fit(seed)),self.db)
            for i in range(1,13):
                f=frame(.48,preference=.75); refs=anchors(.48,i)
                kw=dict(episode=(i-1)//4+1,end=i%4==0,group='synthetic_'+str((i-1)//4+1))
                r=a.tick(f,refs,**kw); p=b.tick(f,refs,**kw)
                self.assertEqual(r['accepted'],p['accepted']); self.assertEqual(a.snapshot(),b.engine.snapshot())
                self.assertFalse(p['evidence']['action_authorized']); self.assertNotIn('signals',p)
            self.assertEqual(b.engine.predict_preference('quiet')['mode'],'stable')
    def test_gate_and_missing(self):
        for seed in SEEDS:
            w=LabWorkspace(Engine(fit(seed)),self.db)
            p=w.tick(frame(.5,authorized=False),anchors(.5,1),episode=1,end=True,group='test1')
            self.assertFalse(p['accepted']); self.assertIsNone(p['preference']); self.assertIsNone(p['computed_state'])
            q=w.tick(frame(.5),(),episode=2,end=True,group='test2')
            self.assertFalse(q['accepted']); self.assertIsNone(q['preference'])
            self.assertFalse(q['evidence']['action_authorized'])
    def test_checkpoint_and_replay(self):
        for seed in SEEDS:
            w=LabWorkspace(Engine(fit(seed)),self.db)
            w.tick(frame(.4),anchors(.4,1),episode=1,group='test1')
            d=json.loads(json.dumps(w.checkpoint())); z=LabWorkspace.restore(d,self.db)
            self.assertEqual(w.engine.snapshot(),z.engine.snapshot())
            kw=dict(episode=1,end=True,group='test1')
            self.assertEqual(w.tick(frame(.9),anchors(.4,2),**kw),z.tick(frame(.9),anchors(.4,2),**kw))
            r=w.correct(2,frame(.4).signals,anchors(.4,2))
            self.assertEqual(r['revision'],2); self.assertFalse(r['action_authorized'])
            z.correct(2,frame(.4).signals,anchors(.4,2))
            self.assertEqual(w.engine.snapshot(),z.engine.snapshot())
            d=w.checkpoint();d['atlas_blob']='bad'
            with self.assertRaises(ValueError):LabWorkspace.restore(d,self.db)

if __name__=='__main__':unittest.main(verbosity=2)
