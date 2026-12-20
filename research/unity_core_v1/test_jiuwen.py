import itertools
import json
import random
import unittest

from .contract import Envelope, assessment, invalidate, reference_relation
from .jiuwen import observe_fixture


def receipt(r, i, **changes):
    row = dict(schema="jiuwen-smoke/1", state="completed", version="0.2.2",
               runs=3, retrieval=r, isolation=i)
    row.update(changes)
    return json.dumps(row).encode()


class JiuwenFixtureTest(unittest.TestCase):
    def test_exhaustive_hidden_alignments_and_seeded_replays(self):
        # Oracle: keep trial-level truth, then forget the pairings as the receipt does.
        masks = list(itertools.product((0, 1), repeat=3))
        buckets = {}
        for a, b in itertools.product(masks, repeat=2):
            joint = sum(x and y for x, y in zip(a, b))
            buckets.setdefault((sum(a), sum(b)), []).append(joint)
        for seed in (261221839, 261221951, 261222067):
            rng = random.Random(seed)
            queries = [(r, i, k) for r, i in buckets for k in (1, 2, 3)]
            rng.shuffle(queries)
            history = {}
            ambiguous = 0
            for r, i, k in queries:
                alignments = buckets[r, i]
                expected = (r >= k, i >= k, all(j >= k for j in alignments),
                            any(j >= k for j in alignments))
                ambiguous += expected[2] != expected[3]
                row = json.loads(receipt(r, i))
                fields = list(row.items())
                rng.shuffle(fields)
                obs = observe_fixture(json.dumps(dict(fields)).encode(), k)
                self.assertEqual(tuple(e.stream for e in obs),
                                 ("retrieved", "isolated", "joint_guaranteed", "joint_possible"))
                self.assertEqual(tuple(e.binary_value for e in obs), expected)
                for e in obs:
                    self.assertNotIn(e.key, history)
                    history[e.key] = e.wire()
                    self.assertEqual(Envelope.read(e.wire()), e)
            self.assertEqual((len(history), ambiguous), (192, 4))
            rng.shuffle(queries)
            for r, i, k in queries:
                for e in observe_fixture(receipt(r, i), k):
                    self.assertEqual(e.wire(), history[e.key])

    def test_no_independent_witness_or_stop_override(self):
        seen = observe_fixture(receipt(2, 2), 2)
        self.assertEqual([e.binary_value for e in seen], [1, 1, 0, 1])
        replay = observe_fixture(receipt(2, 2), 2, invalidation_ref="fixture:retracted")
        for e, withdrawn in zip(seen, replay):
            self.assertIsNone(e.uncertainty)
            self.assertEqual(e.mode, "offline_fixture")
            self.assertEqual(reference_relation(seen[0], e), "shared_or_replayed")
            self.assertEqual(withdrawn, invalidate(e, "fixture:retracted"))
            self.assertEqual(withdrawn.key, e.key)
            self.assertEqual(assessment(withdrawn, stop=False), "invalidated")
            self.assertEqual(assessment(withdrawn, stop=True), "halted")
            self.assertEqual(assessment(e, stop=None), "halted")

    def test_rejects_unusable_or_ambiguous_receipts(self):
        raw = receipt(2, 1)
        for bad in (receipt(True, 1), receipt(2, 4), receipt(1, -1), receipt(1, 1, runs=3.0),
                    receipt(1, 1, version="unknown"), receipt(0, 0, state="error"),
                    b'{"schema":"jiuwen-smoke/1","state":"error","error_type":"Timeout"}',
                    receipt(1, 1, private_text="fixture"), b"[]", b" " * 4097,
                    raw[:-1] + b', "retrieval": 3}'):
            with self.subTest(bad=bad[:80]), self.assertRaises(ValueError):
                observe_fixture(bad, 1)
        for k in (0, 4, True, 1.0):
            with self.assertRaises(ValueError):
                observe_fixture(raw, k)
