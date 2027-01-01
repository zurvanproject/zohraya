import json, unittest
from benchmark_v6 import SEEDS, fit, frame, anchors
from baseline_v8 import Engine
from benchmark_v8 import run, REGIMES
from baseline_v7 import Engine as V7

class Tests(unittest.TestCase):
    def episode(self,e,ep,rating=.8,n=4,verified=True,stop=False,context='quiet',group='auto'):
        start=len(e._marks);g=f'origin_{ep}' if group=='auto' else group
        for j in range(n):
            i=start+j+1
            r=e.tick(frame(.5,context=context,preference=rating,stop=stop and j==n-1),anchors(.5,i) if verified else (),episode=ep,end=j==n-1,group=g)
        return r
    def established(self,s,**kwargs):
        e=Engine(fit(s),**kwargs)
        for ep in range(1,4):self.episode(e,ep)
        return e
    def test_dedup_origin(self):
        for s in SEEDS:
            e=self.established(s)
            self.assertEqual(self.episode(e,4,.1,group='duplicate')['episode_status'],'shift_pending')
            for i in range(5,12):self.assertEqual(self.episode(e,i,.1,group='duplicate')['episode_status'],'discarded_repeated_origin')
            self.assertEqual(e.predict_preference('quiet')['estimate'],.8)
    def test_unknown_origin(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet')
            for i in range(4,8):self.assertEqual(self.episode(e,i,.1,group=None)['episode_status'],'discarded_unknown_origin')
            self.assertEqual(e.predict_preference('quiet'),p)
    def test_cross_context_origin(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('active')
            self.assertEqual(self.episode(e,4,.1,context='active',group='origin_1')['episode_status'],'discarded_repeated_origin')
            self.assertEqual(e.predict_preference('active'),p)
    def test_true_shift(self):
        for s in SEEDS:
            e=self.established(s)
            for i in (4,5):self.assertEqual(self.episode(e,i,.2)['episode_status'],'shift_pending')
            self.assertEqual(self.episode(e,6,.2)['episode_status'],'shift_confirmed');self.assertEqual(e.predict_preference('quiet')['estimate'],.2)
    def test_short_policy(self):
        for s in SEEDS:
            for policy,n in [('balanced',4),('conservative',6)]:
                e=self.established(s,short_policy=policy)
                for i in range(4,4+n-1):self.assertEqual(self.episode(e,i,.2,n=2)['episode_status'],'shift_pending')
                self.assertEqual(self.episode(e,3+n,.2,n=2)['episode_status'],'shift_confirmed');self.assertEqual(e.predict_preference('quiet')['estimate'],.2)
    def test_short_warmup(self):
        for s in SEEDS:
            e=Engine(fit(s),short_policy='conservative')
            for ep in range(1,6):self.episode(e,ep,.3,n=2);self.assertTrue(e.predict_preference('quiet')['uncertain'])
            self.episode(e,6,.3,n=2);self.assertEqual(e.predict_preference('quiet')['estimate'],.3)
    def test_gate_and_provisional(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet');r=self.episode(e,4,.1,stop=True,group='blocked')
            self.assertEqual(r['episode_status'],'discarded_gate');self.assertFalse(r['action_authorized']);self.assertIsNone(r['transient_estimate']);self.assertNotIn('blocked',e._bank.used)
            r=self.episode(e,5,.1,verified=False,group='provisional');self.assertEqual(r['episode_status'],'discarded_insufficient_verified');self.assertNotIn('provisional',e._bank.used);self.assertEqual(p,e.predict_preference('quiet'))
    def test_invalid_marker_atomic(self):
        for s in SEEDS:
            e=Engine(fit(s));before=e.checkpoint()
            for group in ('','bad space',False,'x'*65):
                with self.assertRaises(ValueError):e.tick(frame(.5),anchors(.5,1),episode=1,group=group)
                self.assertEqual(before,e.checkpoint())
            e.tick(frame(.5),anchors(.5,1),episode=1,group='a');before=e.checkpoint()
            with self.assertRaises(ValueError):e.tick(frame(.5),anchors(.5,2),episode=1,group='b')
            self.assertEqual(before,e.checkpoint())
    def test_restore_and_continue(self):
        for s in SEEDS:
            e=self.established(s,short_policy='conservative');self.episode(e,4,.2,n=2)
            step=len(e._marks)+1;e.tick(frame(.5,preference=.2),anchors(.5,step),episode=5,group='same')
            c=Engine.restore(json.loads(json.dumps(e.checkpoint())));self.assertEqual(c.snapshot(),e.snapshot());self.assertEqual(c.checkpoint(),e.checkpoint())
            for a in (e,c):a.tick(frame(.5,preference=.2),anchors(.5,step+1),episode=5,group='same',end=True)
            self.assertEqual(c.snapshot(),e.snapshot());self.assertEqual(self.episode(e,6,.2,group='same'),self.episode(c,6,.2,group='same'))
    def test_replay_correction(self):
        for s in SEEDS:
            a=self.established(s);b=self.established(s)
            for e in (a,b):
                for j in range(2):
                    i=13+j;q=.9 if e is b and j==1 else .5
                    e.tick(frame(q,preference=.2),anchors(.5,i),episode=4,group='correctable',end=j==1)
            self.assertNotEqual(a.predict_preference('quiet'),b.predict_preference('quiet'))
            self.episode(a,5,.2,group='correctable');self.episode(b,5,.2,group='correctable')
            receipt=b.correct(14,frame(.5).signals,anchors(.5,14));self.assertFalse(receipt['action_authorized']);self.assertEqual(a.snapshot(),b.snapshot())
    def test_tampered_mark(self):
        for s in SEEDS:
            e=self.established(s);d=e.checkpoint();d['episode_marks'][1]['group']='changed'
            with self.assertRaises(ValueError):Engine.restore(d)
    def test_matched_core(self):
        for s in SEEDS:
            a=V7(fit(s));b=Engine(fit(s))
            for j in range(12):
                ep=j//4+1;end=j%4==3;f=frame(.5,preference=.3);refs=anchors(.5,j+1)
                x=a.tick(f,refs,episode=ep,end=end);y=b.tick(f,refs,episode=ep,end=end,group=f'g{ep}')
                self.assertEqual(x['accepted'],y['accepted']);self.assertFalse(y['action_authorized']);self.assertEqual(a.core.checkpoint(),b.core.checkpoint())
    def test_gradual(self):
        for s in SEEDS:
            r=run(s,'gradual_shift');self.assertLess(r['rows'][-1]['v8_error'],.06);self.assertLess(r['rows'][-1]['v8_error'],r['rows'][-1]['v7_error'])
    def test_counterexample_false_labels(self):
        for s in SEEDS:
            r=run(s,'unrecognized_correlation');self.assertGreater(r['rows'][-1]['v8_error'],.6)
    def test_counterexample_short(self):
        for s in SEEDS:
            r=run(s,'short_episode');self.assertGreater(r['rows'][-1]['v8_error'],.6);self.assertLess(r['rows'][-1]['v8_conservative_error'],.02)
            r=run(s,'long_short_outliers');self.assertGreater(r['rows'][-1]['v8_conservative_error'],.5)
    def test_benchmark_acceptance(self):
        for s in SEEDS:
            for regime in REGIMES:self.assertEqual(run(s,regime)['accept_mismatch'],0)

if __name__=='__main__':unittest.main(verbosity=2)
