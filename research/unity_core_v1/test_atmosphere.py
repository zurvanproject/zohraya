"""Offline finite-domain experiment: flip one flag, reorder delivery, replay."""
import hashlib
import inspect
from pathlib import Path
from random import Random
import unittest
from unittest.mock import patch

from . import atmosphere
from .contract import Envelope, assessment, invalidate, reference_relation

SEEDS = (261220431, 261220563, 261220697)


class AtmosphereRegression(unittest.TestCase):
    def test_real_classifier_pin(self):
        data = Path(inspect.getfile(atmosphere.decide)).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
                         atmosphere.CLASSIFIER_REV)

    def test_invalid_input_or_unknown_output(self):
        for value in (-1, 128, True, 1.0, "127", {}):
            with self.assertRaises(ValueError):
                atmosphere.observe_case(value)
        with patch.object(atmosphere, "decide", return_value="OTHER"):
            with self.assertRaises(ValueError):
                atmosphere.observe_case(127)

    def test_invalidation_and_external_stop(self):
        e = atmosphere.observe_case(127)
        self.assertEqual(assessment(e, stop=False), "observation_only")
        invalid = Envelope.read(invalidate(e, "fixture:corrected-source").wire())
        self.assertEqual(assessment(invalid, stop=False), "invalidated")
        for stop in (True, None, 0):
            self.assertEqual(assessment(invalid, stop=stop), "halted")

    def test_seeded_flag_perturbation_and_replay(self):
        for seed in SEEDS:
            rng = Random(seed)
            cases = list(range(128))
            rng.shuffle(cases)
            seen, flips = {}, 0
            for idx in cases:
                other = idx ^ (1 << rng.randrange(7))
                a, b, replay = [Envelope.read(atmosphere.observe_case(i).wire())
                                for i in (idx, other, idx)]
                self.assertEqual(a, replay)
                self.assertNotEqual(a.key, b.key)
                self.assertEqual(reference_relation(a, b), "shared_or_replayed")
                for i, e in ((idx, a), (other, b), (idx, replay)):
                    # Oracle over the fixture index, independent of decide().
                    self.assertEqual(e.binary_value, int(i == 127))
                    self.assertEqual((e.sequence, e.sampled_s, e.uncertainty),
                                     (i, float(i), None))
                    self.assertEqual(e.clock, "unity:atmosphere:seven-flags/1:synthetic-seconds")
                    self.assertEqual(seen.setdefault(e.key, e.wire()), e.wire())
                flips += a.binary_value != b.binary_value
            self.assertEqual(len(seen), 128)
            print(f"seed={seed} pairs=128 replay=128 changed_verdicts={flips}")
