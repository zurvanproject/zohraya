import json,unittest
from benchmark_v6 import fit,frame,anchors,SEEDS
from benchmark import run,REGIMES
from pleasure_engine import Engine,PreferenceBank,dependency
from baseline_v8 import Engine as V8

WAVE=(.37,.59,.42,.63,.45,.53)

class Tests(unittest.TestCase):
    def episode(self,e,ep,rating=.8,wave=(.5,)*4,group='auto',verified=True,stop=False,context='quiet'):
        start=len(e._marks);g=f'origin_{ep}' if group=='auto' else group
        for j,q in enumerate(wave):
            v=rating[j] if isinstance(rating,(list,tuple)) else rating
            i=start+j+1
            r=e.tick(frame(q,context=context,preference=v,stop=stop and j==len(wave)-1),anchors(q,i) if verified else (),episode=ep,end=j==len(wave)-1,group=g)
        return r
    def established(self,s,**kwargs):
        e=Engine(fit(s),**kwargs)
        for ep in range(1,4):self.episode(e,ep)
        return e
    def test_trace_copy_unique_labels(self):
        for s in SEEDS:
            with self.subTest(seed=s):
                e=self.established(s);r=self.episode(e,4,.2,WAVE);self.assertEqual(r['episode_status'],'shift_pending')
                for ep in range(5,10):
                    r=self.episode(e,ep,.2,tuple(x+.001 for x in WAVE));self.assertEqual(r['episode_status'],'suspected_trace_dependency');self.assertEqual(r['dependency_match']['episode'],4)
                self.assertEqual(e.predict_preference('quiet')['estimate'],.8)
    def test_short_and_constant_traces_not_proof(self):
        for s in SEEDS:
            e=self.established(s);self.episode(e,4,.2,wave=(.4,.6));r=self.episode(e,5,.2,wave=(.4,.6));self.assertNotEqual(r['episode_status'],'suspected_trace_dependency')
            self.episode(e,6,.2);self.assertNotEqual(self.episode(e,7,.2)['episode_status'],'suspected_trace_dependency')
    def test_declared_group_and_unknown_preserved(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet')
            self.assertEqual(self.episode(e,4,.2,group='origin_1')['episode_status'],'discarded_repeated_origin')
            self.assertEqual(self.episode(e,5,.2,group=None)['episode_status'],'discarded_unknown_origin');self.assertEqual(e.predict_preference('quiet'),p)
    def test_unstable_episode_not_consolidated(self):
        for s in SEEDS:
            e=self.established(s)
            for i in range(4,10):self.assertEqual(self.episode(e,i,(.02,.02,.02,.38,.38,.38),wave=(.5,)*6)['episode_status'],'discarded_unstable_episode')
            self.assertEqual(e.predict_preference('quiet')['estimate'],.8)
    def test_change_confirmation(self):
        for s in SEEDS:
            e=self.established(s);u=e.predict_preference('quiet')['uncertainty_index'];r=self.episode(e,4,.2);self.assertGreater(r['stable_preference']['uncertainty_index'],u);self.assertEqual(r['stable_preference']['estimate'],.8)
            self.episode(e,5,.2);r=self.episode(e,6,.2);self.assertEqual(r['episode_status'],'shift_confirmed');self.assertEqual(r['stable_preference']['estimate'],.2)
    def test_noise_controls_learning_rate(self):
        for s in SEEDS:
            a=self.established(s);b=self.established(s)
            # Matched estimate and direction; different previously observed residual scale.
            b._bank.contexts['quiet']['residuals']=[.10]*5
            x=self.episode(a,4,.67);y=self.episode(b,4,.67)
            self.assertGreater(x['stable_preference']['learning_rate'],y['stable_preference']['learning_rate']);self.assertLess(x['stable_preference']['uncertainty_index'],y['stable_preference']['uncertainty_index'])
    def test_short_history_ambiguity(self):
        for s in SEEDS:
            a=run(s,'independent_short_matched_temporary');b=run(s,'independent_short_matched_change')
            self.assertEqual([x['v9'] for x in a['rows']],[x['v9'] for x in b['rows']]);self.assertGreater(a['rows'][-1]['v9_error'],.5);self.assertLess(b['rows'][-1]['v9_error'],.03)
    def test_repeat_pattern_false_positive_control(self):
        for s in SEEDS:
            a=run(s,'near_copy_unique_labels');b=run(s,'genuine_repeat_pattern');self.assertEqual([x['v9'] for x in a['rows']],[x['v9'] for x in b['rows']]);self.assertLess(a['rows'][-1]['v9_error'],.03);self.assertGreater(b['rows'][-1]['v9_error'],.5)
    def test_gradual_and_noisy_trend(self):
        for s in SEEDS:
            for regime in ('gradual_shift','noisy_drift'):
                r=run(s,regime);self.assertLess(r['rows'][-1]['v9_error'],.08);self.assertLess(r['rows'][-1]['v9_error'],r['rows'][-1]['v8_error'])
    def test_forecast_causal_and_diagnostic(self):
        for s in SEEDS:
            a=self.established(s);b=self.established(s)
            for e in (a,b):
                for j in range(2):e.tick(frame(.5,preference=.2),anchors(.5,13+j),episode=4,group='fresh')
            x=a.tick(frame(.5,preference=.1),anchors(.5,15),episode=4,group='fresh');y=b.tick(frame(.5,preference=.9),anchors(.5,15),episode=4,group='fresh')
            self.assertEqual(x['rating_forecast_before'],y['rating_forecast_before']);self.assertNotEqual(x['affective_alignment']['forecast_error'],y['affective_alignment']['forecast_error']);self.assertFalse(x['action_authorized'])
    def test_forecast_improvement(self):
        for s in SEEDS:
            r=run(s,'within_episode_forecast');self.assertLess(sum(r['forecast']['v9']),sum(r['forecast']['v9_stable_only']))
    def test_gate_and_provisional(self):
        for s in SEEDS:
            e=self.established(s);p=e.predict_preference('quiet');r=self.episode(e,4,.1,stop=True,group='blocked');self.assertEqual(r['episode_status'],'discarded_gate');self.assertIsNone(r['rating_forecast_before']);self.assertIsNone(r['transient_estimate']);self.assertNotIn('blocked',e._bank.used)
            r=self.episode(e,5,.1,verified=False,group='provisional');self.assertEqual(r['episode_status'],'discarded_insufficient_verified');self.assertEqual(e.predict_preference('quiet'),p)
    def test_restore_with_open_episode(self):
        for s in SEEDS:
            e=self.established(s);self.episode(e,4,.2,WAVE);step=len(e._marks)+1
            e.tick(frame(.37,preference=.2),anchors(.37,step),episode=5,group='new');c=Engine.restore(json.loads(json.dumps(e.checkpoint())));self.assertEqual(c.snapshot(),e.snapshot())
            for j,q in enumerate(WAVE[1:],1):
                x=e.tick(frame(q,preference=.2),anchors(q,step+j),episode=5,group='new',end=j==5);y=c.tick(frame(q,preference=.2),anchors(q,step+j),episode=5,group='new',end=j==5);self.assertEqual(x,y)
            self.assertEqual(e.snapshot(),c.snapshot());self.assertEqual(x['episode_status'],'suspected_trace_dependency')
    def test_correction_replay(self):
        for s in SEEDS:
            a=self.established(s);b=self.established(s)
            for e in (a,b):
                for j in range(2):
                    i=13+j;q=.9 if e is b and j==1 else .5;e.tick(frame(q,preference=.2),anchors(.5,i),episode=4,group='correctable',end=j==1)
            self.assertNotEqual(a.predict_preference('quiet'),b.predict_preference('quiet'))
            receipt=b.correct(14,frame(.5).signals,anchors(.5,14));self.assertFalse(receipt['action_authorized']);self.assertEqual(a.snapshot(),b.snapshot())
    def test_invalid_mark_atomic(self):
        for s in SEEDS:
            e=self.established(s);before=e.checkpoint()
            with self.assertRaises(ValueError):e.tick(frame(.5),anchors(.5,13),episode=4,group='bad space')
            self.assertEqual(e.checkpoint(),before)
            d=e.checkpoint();d['episode_marks'][1]['group']='changed'
            with self.assertRaises(ValueError):Engine.restore(d)
    def test_matched_core_and_acceptance(self):
        for s in SEEDS:
            for regime in REGIMES:
                r=run(s,regime);self.assertEqual(r['core_mismatch'],0);self.assertEqual(r['accept_mismatch'],0)

if __name__=='__main__':unittest.main(verbosity=2)
