from pathlib import Path
import random
import unittest

from .anatomy import ANATOMY, PHENOTYPE, observe_design
from .contract import Envelope, assessment, reference_relation

ROOT = Path(__file__).resolve().parents[2] / "runtimes/tadash_body"
COUNTS = {"fingers_per_hand": 5, "toes_per_foot": 3, "horns": 2}
FLAGS = {"digitigrade": True, "sacral_tail": True, "high_energy_core_in_head": False,
         "external_converter_default_active": False}
SEEDS = (261221167, 261221279, 261221389)


class DesignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = tuple((ROOT / p).read_bytes() for p in
                        ("phenotype_v1.json", "anatomy_systems_v01.json"))

    def test_three_seeded_replays_and_source_drift(self):
        cases = [(k, n, n == v) for k, v in COUNTS.items() for n in range(7)]
        cases += [(k, b, b is v) for k, v in FLAGS.items() for b in (False, True)]
        baseline = {}
        for seed in SEEDS:
            rng = random.Random(seed)
            order = cases + rng.choices(cases, k=len(cases))
            rng.shuffle(order)
            seen, positive = set(), set()
            for field, expected, matches in order:
                a, b = observe_design(*self.raw, field, expected)
                self.assertEqual((a.binary_value, b.binary_value), (int(matches),) * 2)
                self.assertEqual((a.source_revision, b.source_revision), (PHENOTYPE, ANATOMY))
                self.assertNotEqual(a.key, b.key)
                self.assertEqual((a.topic, a.sampled_s), (b.topic, b.sampled_s))
                self.assertEqual(reference_relation(a, b), "shared_or_replayed")
                for e in (a, b):
                    self.assertIsNone(e.uncertainty)
                    case = (field, expected, e.stream)
                    self.assertEqual(baseline.setdefault(case, e.wire()), e.wire())
                    seen.add(e.key)
                    if matches:
                        positive.add(e.key)
            self.assertEqual((len(seen), len(positive)), (58, 14))
            for i in range(2):
                damaged = list(self.raw)
                buf = bytearray(damaged[i])
                buf[rng.randrange(len(buf))] ^= 1
                damaged[i] = bytes(buf)
                with self.assertRaisesRegex(ValueError, "revision mismatch"):
                    observe_design(*damaged, "horns", 2)

    def test_type_confusion_and_swapped_sources(self):
        for field, value in [("horns", True), ("horns", 2.0), ("horns", 7),
                             ("digitigrade", 1), ("unknown", False)]:
            with self.assertRaises(ValueError):
                observe_design(*self.raw, field, value)
        with self.assertRaisesRegex(ValueError, "revision mismatch"):
            observe_design(*self.raw[::-1], "horns", 2)

    def test_invalidation_and_independent_stop(self):
        good = observe_design(*self.raw, "horns", 2)
        revoked = observe_design(*self.raw, "horns", 2, invalidation_ref="fixture:withdrawn")
        for e, r in zip(good, revoked):
            self.assertEqual(e.key, r.key)
            self.assertEqual(r, Envelope.read(r.wire()))
            self.assertEqual(assessment(e, stop=False), "observation_only")
            self.assertEqual(assessment(r, stop=False), "invalidated")
            for stop in (True, None):
                self.assertEqual(assessment(e, stop=stop), "halted")
                self.assertEqual(assessment(r, stop=stop), "halted")
