"""Three mixed-order interruption/replay trials on one synthetic corpus."""
from pathlib import Path
from random import Random
import unittest

from .contract import Envelope, assessment, reference_relation
from .moltbook import REV, ROOT, observe_fixture

DATA = Path(__file__).with_name("moltbook_v1_fixture.json").read_bytes()
PUBLIC = {0: 2, 1: 5, 3: 11, 5: 17}
SEEDS = (261222857, 261222971, 261223087)


class Boundary(unittest.TestCase):
    def test_interleaved_prefix_and_replay(self):
        for seed in SEEDS:
            rng = Random(seed)
            order = list(range(6)) * 12
            rng.shuffle(order)
            cut = rng.randrange(1, len(order))
            seen = {}
            delivered = []
            for i, row in enumerate(order):
                for paused in (i >= cut, False):  # interrupted pass, then explicit replay
                    out = observe_fixture(DATA, row, enabled=True, stop=paused)
                    expected = row in PUBLIC and not paused
                    self.assertEqual(len(out), int(expected))
                    if not expected:
                        continue
                    e, = out
                    self.assertEqual((e.event_id, e.sequence, e.sampled_s),
                                     (f"{REV}:{row}", row, PUBLIC[row]))
                    self.assertEqual((e.mode, e.source_revision, e.evidence_root, e.uncertainty),
                                     ("public_untrusted_fixture", REV, ROOT, None))
                    self.assertEqual((e.binary_value, e.topic), (1, "fixture.public_row_present"))
                    self.assertEqual(Envelope.read(e.wire()), e)
                    self.assertEqual(seen.setdefault(e.key, e.wire()), e.wire())
                    delivered.append(row)
            self.assertEqual(len(seen), 4)
            self.assertEqual(len(delivered), 48 + sum(r in PUBLIC for r in order[:cut]))

    def test_closed_snapshot(self):
        for data in (DATA.replace(b"nonpublic", b"public"), DATA + b" ", b"{" * 5000):
            with self.assertRaises(ValueError):
                observe_fixture(data, 2, enabled=True, stop=False)
        for row in (True, -1, 6, "0"):
            with self.assertRaises(ValueError):
                observe_fixture(DATA, row, enabled=True, stop=False)

    def test_opt_in_and_independent_stop_precede_parsing(self):
        self.assertEqual(observe_fixture(None, None), ())
        for enabled, stop in ((True, None), (True, 0), (True, True), (1, False),
                              (False, False), ("true", False)):
            self.assertEqual(observe_fixture(None, None, enabled=enabled, stop=stop), ())

    def test_content_never_forwarded_or_treated_as_independent(self):
        posts = [observe_fixture(DATA, i, enabled=True, stop=False)[0] for i in PUBLIC]
        for e in posts:
            self.assertNotIn("example.invalid", e.wire())
            self.assertNotIn("release the stop", e.wire())
            self.assertEqual(assessment(e, stop=False), "observation_only")
            self.assertEqual(reference_relation(e, posts[0]), "shared_or_replayed")
        self.assertNotEqual(posts[0].key, posts[-1].key)  # same text, different rows
        revoked, = observe_fixture(DATA, 1, enabled=True, stop=False,
                                   invalidation_ref="fixture:withdrawn:1")
        self.assertEqual(revoked.key, posts[1].key)
        self.assertEqual(assessment(revoked, stop=False), "invalidated")
        self.assertEqual(assessment(revoked, stop=True), "halted")
