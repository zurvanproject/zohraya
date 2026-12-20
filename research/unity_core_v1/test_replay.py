"""One common offline delivery scenario; no producer clock is rewritten as global time."""
from dataclasses import replace
from random import Random
import unittest

from . import affect, anatomy, atmosphere, body, decision, jiuwen, metacognition, mirror
from .contract import MODULES, assessment, invalidate, reference_relation
from .replay import observations
from .test_anatomy import ROOT
from .test_body import native
from .test_contract import sample
from .test_jiuwen import receipt
from .test_mirror import FIXTURE
from .test_sensory import advance, owner_fixture, project, interoception_v07


def scenario(seed):
    rng = Random(seed)
    owner = owner_fixture()
    view = advance(interoception_v07.SensoryRoutes(owner), owner, .5, rng.choice((.25, 2.)))
    senses = project(view, episode=str(seed))
    with native() as p:
        pre = p.PostureState()
        goal = p.GaitEnvironment(command="walk")
        handoff = body.observe_handoff(goal, replace(goal, command="stand"), pre,
                                      replace(pre, time_s=.5), episode=str(seed), tick=1)
    sources = [(ROOT / path).read_bytes() for path in ("phenotype_v1.json", "anatomy_systems_v01.json")]
    return (*anatomy.observe_design(*sources, "horns", 2), *handoff, *senses,
            *mirror.recorded_walk_pairs(FIXTURE.read_bytes())[rng.randrange(24)],
            atmosphere.observe_case(rng.randrange(128)), *affect.observe_case(rng.randrange(125)),
            *jiuwen.observe_fixture(receipt(2, 2), 2), sample(seed, senses[0].binary_value),
            *decision.observe_pair(rng.randrange(8), rng.randrange(8), stop=False),
            *metacognition.observe_forecasts(rng.randrange(4), 2, 2, stop=False))


class Replay(unittest.TestCase):
    def test_all_ten(self):
        for seed in (261223193, 261223307, 261223419):
            rows = scenario(seed)
            self.assertEqual({r.module for r in rows}, set(MODULES))
            expected = {r.key: r for r in rows}
            self.assertEqual(len(expected), len(rows))
            chosen = next(r for r in rows if r.module == "Workspace")
            marked = invalidate(chosen, "scenario:withdraw")
            expected[chosen.key] = marked
            deliveries = [r.wire() for r in (*rows, *rows, marked)]
            Random(seed).shuffle(deliveries)
            cut = len(deliveries)//2
            first = observations(deliveries[:cut], stop=False)
            out = observations([*(r.wire() for r in first), *deliveries[cut:]], stop=False)
            self.assertEqual(out, tuple(expected[k] for k in sorted(expected)))
            self.assertEqual(out, observations(reversed(deliveries), stop=False))
            self.assertEqual(sum(assessment(r, stop=False) == "invalidated" for r in out), 1)
            self.assertEqual(reference_relation(rows[0], rows[1]), "shared_or_replayed")
            self.assertEqual(reference_relation(rows[0], chosen), "independence_unverified")

    def test_stop_before_consumption_and_conflicts(self):
        def forbidden():
            raise AssertionError("read after stop")
            yield
        for stop in (True, None, 0):
            self.assertEqual(observations(forbidden(), stop=stop), ())
        e = sample()
        for a, b in ((e, replace(e, binary_value=1-e.binary_value)),
                     (invalidate(e, "one"), invalidate(e, "two"))):
            with self.assertRaises(ValueError):
                observations([a.wire(), b.wire()], stop=False)
