"""Seeded offline replay of exported records, without invoking the exporter."""
from datetime import datetime, timezone
from pathlib import Path
from random import Random
import unittest

from .contract import Envelope, assessment, invalidate, reference_relation
from .mirror import RECORDING_SHA256, recorded_walk_pairs

FIXTURE = Path(__file__).resolve().parents[2] / "examples/nasuraya_body_mirror/frames.json"
SEEDS = (261220109, 261220223, 261220359)


class MirrorRegression(unittest.TestCase):
    def test_pin_precedes_decoding(self):
        src = FIXTURE.read_bytes()
        for other in (src.replace(b'"protect"', b'"walk"', 1), src + b" ", b"bad"):
            with self.assertRaisesRegex(ValueError, "pinned"):
                recorded_walk_pairs(other)

    def test_same_clock_different_history(self):
        pairs = recorded_walk_pairs(FIXTURE.read_bytes())
        normal, sleep = pairs[0][0], pairs[12][0]
        self.assertEqual((normal.sequence, normal.sampled_s), (sleep.sequence, sleep.sampled_s))
        self.assertNotEqual(normal.key, sleep.key)
        self.assertEqual(reference_relation(normal, sleep), "independence_unverified")
        marked = Envelope.read(invalidate(sleep, "review:frame-1").wire())
        self.assertEqual(assessment(marked, stop=False), "invalidated")
        for stop in (True, None):
            self.assertEqual(assessment(marked, stop=stop), "halted")

    def test_reordered_and_repeated_delivery(self):
        pairs = recorded_walk_pairs(FIXTURE.read_bytes())
        self.assertEqual(len(pairs), 24)
        # Independent expected trace from the two published scenarios: normal
        # always walks, sleep first requests walk/protect then only observes.
        start = datetime(2026, 1, 1, 0, 0, 8, tzinfo=timezone.utc).timestamp()
        for seed in SEEDS:
            rng = Random(seed)
            order = list(range(24)) + rng.choices(range(24), k=72)
            rng.shuffle(order)
            seen, conflicts = {}, 0
            for i in order:
                requested, actual = (Envelope.read(e.wire()) for e in pairs[i])
                self.assertEqual((requested.binary_value, actual.binary_value),
                                 (int(i <= 12), int(i < 12)))
                self.assertEqual(reference_relation(requested, actual), "shared_or_replayed")
                self.assertNotEqual(requested.key, actual.key)
                for field, e in (("requested", requested), ("actual", actual)):
                    self.assertEqual((e.topic, e.sequence, e.sampled_s, e.uncertainty),
                                     (f"recorded.{field}==walk", i % 12 + 1, start + i % 12, None))
                    self.assertEqual(e.source_revision, RECORDING_SHA256)
                    self.assertEqual(assessment(e, stop=False), "observation_only")
                    self.assertEqual(seen.setdefault(e.key, e.wire()), e.wire())
                conflicts += requested.binary_value != actual.binary_value
            self.assertEqual(len(seen), 48)
            print(f"seed={seed} deliveries=96 distinct_frames=24 request_actual_differences={conflicts}")
