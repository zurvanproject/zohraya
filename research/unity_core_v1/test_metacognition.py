import hashlib
import itertools
import random
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import nasu_self_knowledge_lab as native
from . import metacognition as meta
from .contract import Envelope, assessment, reference_relation

SEEDS = (261222509, 261222631, 261222743)


def oracle(bits, a, b):
    # Parity truth table for 2 and 3, as correctness targets in quarters.
    u, v = ((0, 4), (4, 4), (0, 0), (4, 0))[bits]
    exact = a == u and b == v
    # The five allowed confidence values lie in five different bins.
    balanced = a + b == u + v if a == b else exact
    return {"both_correct": u == v == 4, "zero_bin_gap": balanced, "zero_brier": exact}


class MetacognitionTests(unittest.TestCase):
    def test_pinned_native(self):
        data = Path(native.__file__).read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest(),
                         meta.SCORER_REV)

    def checked(self, coords):
        rows = meta.observe_forecasts(*coords, stop=False)
        self.assertEqual({r.stream: r.binary_value for r in rows}, oracle(*coords))
        self.assertEqual(len(rows), 3)
        slot = coords[0] * 25 + coords[1] * 5 + coords[2]
        for r in rows:
            self.assertEqual((r.sequence, r.sampled_s), (slot, float(slot)))
            self.assertEqual(Envelope.read(r.wire()), r)
            self.assertIsNone(r.uncertainty)
            self.assertEqual(reference_relation(r, rows[0]), "shared_or_replayed")
        return {r.key: r.wire() for r in rows}

    def test_seeded_grid_perturbation_replay(self):
        for seed in SEEDS:
            rng = random.Random(seed)
            grid = list(itertools.product(range(4), range(5), range(5)))
            rng.shuffle(grid)
            seen = {}
            for coords in grid:
                first = self.checked(coords)
                self.assertTrue(seen.keys().isdisjoint(first))
                seen.update(first)
                bits, a, b = coords
                changed = self.checked((bits ^ (1 << rng.randrange(2)), a, b))
                self.assertTrue(first.keys().isdisjoint(changed))
                self.assertEqual(first, self.checked(coords))
            self.assertEqual(len(seen), 300)

    def test_balanced_errors_do_not_mean_perfect_forecasts(self):
        for bits in (0, 3):
            rows = meta.observe_forecasts(bits, 2, 2, stop=False)
            self.assertEqual({e.stream: e.binary_value for e in rows},
                             {"both_correct": 0, "zero_bin_gap": 1, "zero_brier": 0})
            marked = meta.observe_forecasts(bits, 2, 2, stop=False, invalidation_ref="fixture:retracted")
            for e, m in zip(rows, marked):
                self.assertEqual(e.key, m.key)
                self.assertEqual(assessment(m, stop=False), "invalidated")
                self.assertEqual(assessment(m, stop=True), "halted")

    def test_independent_stop_and_input_bounds(self):
        with patch.object(meta, "calibration_preview", side_effect=AssertionError("scored")):
            for stop in (True, None, 0, ""):
                self.assertEqual(meta.observe_forecasts(None, None, None, stop=stop), ())
        for args in ((True, 0, 0), (4, 0, 0), (0, -1, 0), (0, 1.0, 0), (0, 0, 5)):
            with self.assertRaises(ValueError):
                meta.observe_forecasts(*args, stop=False)
