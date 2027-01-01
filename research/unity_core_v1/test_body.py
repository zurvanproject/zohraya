from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha1
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

from .body import observe_handoff, POSTURE_REV
from .contract import Envelope, assessment, reference_relation

NATIVE = (Path(__file__).resolve().parents[2] /
          "runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/body_v06")
SEEDS = (261221503, 261221617, 261221729)


@contextmanager
def native():
    # The retained source uses absolute sibling imports. Keep them test-local.
    with patch.dict(sys.modules), patch.object(sys, "path", [str(NATIVE), *sys.path]):
        from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08.body_v06 import posture_step as p
        yield p


class BodyTest(unittest.TestCase):
    def test_actual_source(self):
        with native() as p:
            b = Path(p.__file__).read_bytes().replace(b"\r\n", b"\n")
            self.assertEqual(sha1(f"blob {len(b)}\0".encode()+b).hexdigest(), POSTURE_REV)

    def test_three_seed_handoffs(self):
        with native() as p:
            for seed in SEEDS:
                rng = Random(seed)
                prev = p.PostureState()
                walk_without_landing = protected = 0
                for tick in range(1, 65):
                    request, hold = rng.randrange(2), rng.randrange(2)
                    landed = rng.choice(("none", "none", "walk", "protective"))
                    # The last fixture ends in failure before touchdown.
                    terminal = tick == 64
                    if terminal:
                        landed = "none"
                    cmd = ("stand", "walk")[request]
                    goal = p.GaitEnvironment(command=cmd)
                    chosen = replace(goal, command="stand" if hold else cmd)
                    post = replace(prev, time_s=prev.time_s+rng.choice((.125,.25)),
                                   walk_steps=prev.walk_steps+(landed=="walk"),
                                   protective_steps=prev.protective_steps+(landed=="protective"),
                                   phase="failed" if terminal else "double_support")
                    args = (goal, chosen, prev, post)
                    kw = dict(episode=str(seed), tick=tick)
                    rows = observe_handoff(*args, **kw)
                    expected = (request, request and not hold, landed=="walk",
                                landed=="protective", terminal)
                    self.assertEqual(tuple(e.binary_value for e in rows), expected)
                    self.assertEqual([e.sampled_s for e in rows], [prev.time_s]*2+[post.time_s]*3)
                    self.assertEqual(len({e.key for e in rows}), 5)
                    self.assertEqual(tuple(Envelope.read(e.wire()) for e in rows),
                                     observe_handoff(*args, **kw))
                    for e in rows:
                        self.assertEqual(reference_relation(rows[0],e), "shared_or_replayed")
                        self.assertIsNone(e.uncertainty)
                    walk_without_landing += bool(expected[1] and not expected[2])
                    protected += expected[3]
                    prev = post
                self.assertGreater(min(walk_without_landing, protected), 0)
                print(f"seed={seed} selected_walk_no_walk_touchdown={walk_without_landing} protective={protected}")

    def test_reject_bad_transition_and_keep_independent_stop(self):
        with native() as p:
            g, a = p.GaitEnvironment(), p.PostureState(walk_steps=2)
            b = replace(a, time_s=.25)
            for chosen, old, new in ((replace(g, tail_enabled=False), a,b),
                                     (g,replace(a, phase="failed"),b), (g,a,a),
                                     (g,a,replace(b,walk_steps=1)), (g,a,replace(b,walk_steps=True)),
                                     (g,a,replace(b,walk_steps=3,protective_steps=1)),
                                     (g,a,replace(b,walk_steps=3,phase="failed"))):
                with self.assertRaises(ValueError):
                    observe_handoff(g,chosen,old,new,episode="e",tick=1)
            args = (g,g,a,b)
            kw = dict(episode="e",tick=1)
            first = observe_handoff(*args, **kw)
            withdrawn = observe_handoff(*args, **kw, invalidation_ref="fixture:withdrawn")
            for x,y in zip(first,withdrawn):
                self.assertEqual(x.key,y.key)
                self.assertEqual(assessment(y,stop=False), "invalidated")
                self.assertEqual(assessment(y,stop=None), "halted")
                self.assertEqual(assessment(x,stop=True), "halted")
