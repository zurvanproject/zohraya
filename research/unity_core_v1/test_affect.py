"""Offline matched-goal intervention, cue vs derived appraisal, stable replay."""
from hashlib import sha1
from pathlib import Path
from random import Random
import unittest
from unittest.mock import patch

from . import affect
from .contract import Envelope, assessment, reference_relation

SEEDS = (261220811, 261220947, 261221053)


class AffectRegression(unittest.TestCase):
    def test_pinned_real_estimator(self):
        data = Path(affect.spectrum.__file__).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), affect.SPECTRUM_REV)

    def test_bad_inputs_and_invalid_estimate(self):
        for idx in (True, -1, 125, 1.0, "0"):
            with self.assertRaises(ValueError):
                affect.observe_case(idx)
        for value in (True, float("nan"), float("inf"), -1, 2):
            with patch.object(affect.spectrum, "innovations", return_value={"hope": value}):
                with self.assertRaises(ValueError):
                    affect.observe_case(124)

    def test_source_invalidation_and_stop(self):
        original = affect.observe_case(124)
        for e, before in zip(affect.observe_case(124, invalidation_ref="fixture:withdrawn"), original):
            self.assertEqual(e.key, before.key)
            self.assertEqual(assessment(before, stop=False), "observation_only")
            self.assertEqual(assessment(Envelope.read(e.wire()), stop=False), "invalidated")
            self.assertEqual(assessment(e, stop=True), "halted")
            self.assertEqual(assessment(before, stop=None), "halted")

    def test_matched_context_and_replay(self):
        for seed in SEEDS:
            rng = Random(seed)
            cases = list(range(125))
            rng.shuffle(cases)
            seen, flips = {}, 0
            for case in cases:
                other = case - case % 5 + (case % 5 + rng.randrange(1, 5)) % 5
                pairs = []
                for idx in (case, other, case):
                    cue, appraisal = (Envelope.read(e.wire()) for e in affect.observe_case(idx))
                    p, c, g = idx // 25, idx // 5 % 5, idx % 5
                    # Exact integer oracle for 3/5 * (p/4) * (c/4) * (g/4) >= 1/4.
                    self.assertEqual((cue.binary_value, appraisal.binary_value),
                                     (int(p >= 2), int(3 * p * c * g >= 80)))
                    self.assertNotEqual(cue.key, appraisal.key)
                    self.assertNotEqual(cue.topic, appraisal.topic)
                    self.assertEqual(reference_relation(cue, appraisal), "shared_or_replayed")
                    for e in (cue, appraisal):
                        self.assertEqual((e.sequence, e.sampled_s, e.uncertainty), (idx, float(idx), None))
                        self.assertEqual(seen.setdefault(e.key, e.wire()), e.wire())
                    pairs.append((cue, appraisal))
                first, changed, replay = pairs
                self.assertEqual(first, replay)
                self.assertEqual(first[0].binary_value, changed[0].binary_value)
                self.assertEqual(reference_relation(first[1], changed[1]), "shared_or_replayed")
                flips += first[1].binary_value != changed[1].binary_value
            self.assertEqual(len(seen), 250)
            self.assertGreater(flips, 0)
            print(f"seed={seed} matched_pairs=125 changed_appraisals={flips}")
