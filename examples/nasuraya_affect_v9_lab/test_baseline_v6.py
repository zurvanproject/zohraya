import json, unittest, random
from dataclasses import replace
from baseline_v6 import Engine, Reference, quorum
from benchmark_v6 import SEEDS, fit, frame, anchors, transfer

class Tests(unittest.TestCase):
    def test_quorum_outlier(self):
        for s in SEEDS:
            rng=random.Random(s);q=rng.uniform(.25,.6);r=Engine(fit(s)).tick(frame(q), (Reference('ref_a',q+.25,1),Reference('ref_b',q,1),Reference('ref_c',q,1)))
            self.assertTrue(r['accepted']);self.assertEqual(r['reference_votes'],['b','c'])
    def test_stale_and_duplicate(self):
        for s in SEEDS:
            e=Engine(fit(s));r=e.tick(frame(.5),(Reference('ref_b',.5,1),Reference('ref_b_copy',.5,1)));self.assertFalse(r['accepted']);self.assertTrue(e.tick(frame(.5),anchors(.5,2))['accepted'])
            for i in range(3,7):self.assertTrue(e.tick(frame(.5),anchors(.5,2))['accepted'])
            self.assertFalse(e.tick(frame(.5),anchors(.5,2))['accepted'])
    def test_strict_policy(self):
        for s in SEEDS:
            e=Engine(fit(s),provisional_ttl=0);self.assertTrue(e.tick(frame(.5),anchors(.5,1))['accepted']);self.assertFalse(e.tick(frame(.5))['accepted']);c=Engine.restore(e.checkpoint());self.assertFalse(c.tick(frame(.5))['accepted']);self.assertTrue(c.tick(frame(.5),anchors(.5,4))['accepted'])
    def test_conflict_resets(self):
        for s in SEEDS:
            e=Engine(fit(s));e.tick(frame(.5),anchors(.5,1));r=e.tick(frame(.5),(Reference('ref_a',.5,2),Reference('ref_b',.8,2)));self.assertFalse(r['accepted']);self.assertFalse(e.tick(frame(.5))['accepted'])
    def test_reference_ambiguity(self):
        for s in SEEDS:
            q=random.Random(s).uniform(.25,.6);a,reason,_=quorum((Reference('ref_a',q,1),Reference('ref_b',q+.06,1),Reference('ref_c',q+.12,1)),1);self.assertIsNone(a);self.assertEqual(reason,'ambiguous_quorum')
    def test_gate_redaction(self):
        for s in SEEDS:
            e=Engine(fit(s));e.tick(frame(.5),anchors(.5,1));before=e.snapshot();r=e.tick(frame(.9,stop=True),anchors(.9,2));self.assertFalse(r['accepted']);self.assertFalse(r['action_authorized']);self.assertEqual(before['ratings'],e.snapshot()['ratings']);self.assertEqual(before['inner']['monitor'],e.snapshot()['inner']['monitor']);rev=e.checkpoint()['events'][-1]['revisions'][0];self.assertFalse(rev['refs']);self.assertFalse(rev['frame']['signals'])
    def test_future_and_invalid_atomic(self):
        for s in SEEDS:
            e=Engine(fit(s));before=e.checkpoint();
            for refs in (anchors(.5,2),(Reference('ref_a',float('nan'),1),),(Reference('ref_a',.5,1),Reference('ref_a',.5,1))):
                with self.assertRaises(ValueError):e.tick(frame(.5),refs)
                self.assertEqual(e.checkpoint(),before)
    def test_restore_future(self):
        for s in SEEDS:
            e=Engine(fit(s));e.tick(frame(.5),anchors(.5,1));clone=Engine.restore(json.loads(json.dumps(e.checkpoint())));rng=random.Random(s)
            for i in range(2,252):
                q=rng.random();f=frame(q);refs=anchors(q,i) if i%5==1 else ();self.assertEqual(e.tick(f,refs),clone.tick(f,refs))
            self.assertEqual(e.snapshot(),clone.snapshot())
    def test_correction_replay(self):
        for s in SEEDS:
            a=Engine(fit(s));b=Engine(fit(s));rng=random.Random(s)
            for i in range(1,101):
                q=rng.uniform(.25,.65);f=frame(q);refs=anchors(q,i) if i%5==1 else ();a.tick(f,refs);b.tick(frame(.95) if i==96 else f,anchors(.95,i) if i==96 else refs)
                if i==96:target=f;target_refs=refs
            b.correct(96,target.signals,target_refs);self.assertEqual(a.snapshot(),b.snapshot());self.assertEqual(b.snapshot(),Engine.restore(b.checkpoint()).snapshot())
    def test_revision_invalid(self):
        for s in SEEDS:
            e=Engine(fit(s));e.tick(frame(.5),anchors(.5,1));e.correct(1,frame(.6).signals,anchors(.6,1));d=e.checkpoint();d['events'][0]['revisions'][1]['frame']['preference']=.1
            with self.assertRaises(ValueError):Engine.restore(d)
    def test_transfer(self):
        for s in SEEDS:
            r=transfer(s);self.assertEqual(r['prediction']['mode'],'tentative_transfer');self.assertTrue(r['prediction']['uncertain']);self.assertLess(r['aligned_error'],.3);self.assertGreater(r['reversed_error'],.3);self.assertLess(r['after_error'],.05)
    def test_negative_control_all_corrupt(self):
        for s in SEEDS:
            e=Engine(fit(s));r=e.tick(frame(.8),anchors(.8,1));self.assertTrue(r['accepted']);self.assertGreater(abs(r['estimate']-.4),.15);self.assertFalse(r['subjective_claim'])
if __name__=='__main__':unittest.main(verbosity=2)
