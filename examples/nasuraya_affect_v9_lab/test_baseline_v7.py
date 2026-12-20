import json, unittest, random
from dataclasses import replace
from benchmark_v6 import SEEDS, fit, frame, anchors
from baseline_v7 import Engine
from benchmark_v7 import run

class Tests(unittest.TestCase):
    def episode(self,e,ep,rating=.8,n=4,verified=True,stop=False,context='quiet'):
        start=len(e._marks)
        for j in range(n):
            i=start+j+1
            r=e.tick(frame(.5,context=context,preference=rating,stop=stop and j==n-1),anchors(.5,i) if verified else (),episode=ep,end=j==n-1)
        return r
    def established(self,s):
        e=Engine(fit(s))
        for ep in range(1,4):self.episode(e,ep)
        return e
    def test_one_long_outlier(self):
        for s in SEEDS:
            r=run(s,'one_long_outlier');self.assertLess(r['rows'][-1]['v7_error'],.02);self.assertGreater(r['rows'][-1]['v6_error'],.4)
    def test_confirmed_shift(self):
        for s in SEEDS:
            e=self.established(s)
            for i in (4,5):
                self.assertEqual(self.episode(e,i,.2)['episode_status'],'shift_pending');self.assertEqual(e.predict_preference('quiet')['estimate'],.8)
            self.assertEqual(self.episode(e,6,.2)['episode_status'],'shift_confirmed');self.assertEqual(e.predict_preference('quiet')['estimate'],.2)
    def test_provisional_not_committed(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet');r=self.episode(e,4,.1,verified=False)
            self.assertTrue(r['accepted']);self.assertEqual(r['episode_status'],'discarded_insufficient_verified');self.assertEqual(p,e.predict_preference('quiet'))
    def test_gate_invalidates_episode(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet');r=self.episode(e,4,.1,stop=True)
            self.assertEqual(r['episode_status'],'discarded_gate');self.assertEqual(p,e.predict_preference('quiet'));self.assertFalse(r['action_authorized']);self.assertIsNone(r['transient_estimate'])
            rec=e.checkpoint()['inner']['events'][-1]['revisions'][0];self.assertFalse(rec['refs']);self.assertFalse(rec['frame']['signals'])
    def test_open_episode_not_committed(self):
        for s in SEEDS:
            e=self.established(s);before=e.predict_preference('quiet')
            for i in range(13,25):r=e.tick(frame(.5,preference=.1),anchors(.5,i),episode=4)
            self.assertAlmostEqual(r['transient_estimate'],.1);self.assertEqual(before,e.predict_preference('quiet'))
            clone=Engine.restore(json.loads(json.dumps(e.checkpoint())));self.assertEqual(clone.snapshot(),e.snapshot())
    def test_short_episode(self):
        for s in SEEDS:
            e=self.established(s);before=e.predict_preference('quiet');r=self.episode(e,4,.1,n=2)
            self.assertEqual(r['episode_status'],'discarded_insufficient_verified');self.assertEqual(before,e.predict_preference('quiet'))
    def test_new_context(self):
        for s in SEEDS:
            e=self.established(s)
            self.assertEqual(e.predict_preference('active')['estimate'],.5)
            for ep in range(4,6):self.episode(e,ep,.2,context='active');self.assertTrue(e.predict_preference('active')['uncertain'])
            self.episode(e,6,.2,context='active');self.assertEqual(e.predict_preference('active')['estimate'],.2);self.assertEqual(e.predict_preference('quiet')['estimate'],.8)
    def test_inconsistent_candidate(self):
        for s in SEEDS:
            e=self.established(s)
            for ep,x in enumerate((.1,.4,.1,.8),4):self.episode(e,ep,x)
            self.assertEqual(e.predict_preference('quiet')['estimate'],.8);self.assertEqual(e.predict_preference('quiet')['pending'],0)
    def test_invalid_marker_atomic(self):
        for s in SEEDS:
            e=Engine(fit(s));before=e.checkpoint()
            for ep,end in ((2,True),(True,True),(1,1)):
                with self.assertRaises(ValueError):e.tick(frame(.5),anchors(.5,1),episode=ep,end=end)
                self.assertEqual(before,e.checkpoint())
            e.tick(frame(.5),anchors(.5,1),episode=1);before=e.checkpoint()
            with self.assertRaises(ValueError):e.tick(frame(.5,context='active'),anchors(.5,2),episode=1)
            self.assertEqual(before,e.checkpoint())
    def test_restore_and_continue(self):
        for s in SEEDS:
            e=self.established(s);self.episode(e,4,.2);self.episode(e,5,.2);clone=Engine.restore(json.loads(json.dumps(e.checkpoint())))
            self.assertEqual(e.snapshot(),clone.snapshot());self.assertEqual(self.episode(e,6,.2),self.episode(clone,6,.2));self.assertEqual(e.snapshot(),clone.snapshot())
    def test_correction_replay(self):
        for s in SEEDS:
            a=self.established(s);b=self.established(s)
            # Three verified frames: one excluded on B, so the closed episode cannot vote.
            for j in range(3):
                i=13+j;f=frame(.5,preference=.2)
                a.tick(f,anchors(.5,i),episode=4,end=j==2)
                b.tick(frame(.9,preference=.2) if j==2 else f,anchors(.5,i),episode=4,end=j==2)
            self.assertNotEqual(a.predict_preference('quiet'),b.predict_preference('quiet'))
            b.correct(15,frame(.5).signals,anchors(.5,15));self.assertEqual(a.snapshot(),b.snapshot())
            self.assertEqual(b.snapshot(),Engine.restore(json.loads(json.dumps(b.checkpoint()))).snapshot())
    def test_tampered_mark(self):
        for s in SEEDS:
            e=self.established(s);d=e.checkpoint();d['episode_marks'][0]['episode']=2
            with self.assertRaises(ValueError):Engine.restore(d)
    def test_negative_short_true_shift(self):
        for s in SEEDS:
            r=run(s,'genuine_short_shift');self.assertGreater(r['rows'][-1]['v7_error'],.5)
    def test_negative_false_independence(self):
        for s in SEEDS:
            r=run(s,'correlated_episode_labels');self.assertGreater(r['rows'][-1]['v7_error'],.6)
    def test_acceptance_preserved(self):
        from benchmark_v7 import REGIMES
        for s in SEEDS:
            for regime in REGIMES:self.assertEqual(run(s,regime)['accept_mismatch'],0)
if __name__=='__main__':unittest.main(verbosity=2)
