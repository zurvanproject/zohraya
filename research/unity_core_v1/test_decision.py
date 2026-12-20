import random
import unittest
from unittest.mock import patch

from . import decision
from .contract import Envelope, assessment, reference_relation

SEEDS = (261222173, 261222289, 261222397)


def oracle(a, b):
    # With default policy all high-harm profiles exceed .65, even at full confidence.
    # For eligible profiles score*40 = 20 + 8*benefit - 5*low_confidence.
    eligible = [p < 4 for p in (a, b)]
    us = [((p // 2) % 2) / 2 for p in (a, b)]
    choices = [(20 + 8 * (p % 2) - 5 * ((p // 2) % 2), -us[i], -i)
               for i, p in enumerate((a, b)) if eligible[i]]
    winner = -max(choices)[2] if choices else None
    return {"A.eligible": (int(eligible[0]), us[0]), "B.eligible": (int(eligible[1]), us[1]),
            "A.selected": (int(winner == 0), us[0]), "B.selected": (int(winner == 1), us[1]),
            "abstained": (int(winner is None), max(us) if winner is None else us[winner])}


class DecisionTests(unittest.TestCase):
    def test_ranker_revision(self):
        from hashlib import sha1
        from pathlib import Path
        from runtimes.tadash_body import decision_core
        data = Path(decision_core.__file__).read_bytes()
        blob = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        self.assertEqual(sha1(blob).hexdigest(), decision.RANKER_REV)

    def checked(self, a, b):
        rows = decision.observe_pair(a, b, stop=False)
        self.assertEqual(len(rows), 5)
        self.assertEqual({e.stream: (e.binary_value, e.uncertainty) for e in rows}, oracle(a, b))
        self.assertTrue(all(Envelope.read(e.wire()) == e and
                            e.sequence == a * 8 + b and e.sampled_s == e.sequence
                            for e in rows))
        return {e.key: e.wire() for e in rows}

    def test_seeded_replay_and_counterfactual(self):
        for seed in SEEDS:
            rng = random.Random(seed)
            cases = [(a, b) for a in range(8) for b in range(8)]
            rng.shuffle(cases)
            seen = {}
            for a, b in cases:
                baseline = self.checked(a, b)
                self.assertTrue(seen.keys().isdisjoint(baseline))
                seen.update(baseline)
                # Toggle one randomly chosen profile bit on one side, then replay.
                mask = 1 << rng.randrange(3)
                altered = (a ^ mask, b) if rng.randrange(2) else (a, b ^ mask)
                other = self.checked(*altered)
                self.assertTrue(baseline.keys().isdisjoint(other))
                self.assertEqual(baseline, self.checked(a, b))
            self.assertEqual(len(seen), 320)

    def test_stop_blocks_ranking_and_invalidation_preserves_identity(self):
        with patch.object(decision, "DecisionCore", side_effect=AssertionError("ranked")):
            for stop in (True, None, 0, ""):
                self.assertEqual(decision.observe_pair(0, 1, stop=stop), ())
        rows = decision.observe_pair(0, 1, stop=False)
        marked = decision.observe_pair(0, 1, stop=False, invalidation_ref="fixture:withdrawn")
        for e, m in zip(rows, marked):
            self.assertEqual(e.key, m.key)
            self.assertEqual(reference_relation(e, rows[-1]), "shared_or_replayed")
            self.assertEqual(assessment(e, stop=False), "observation_only")
            self.assertEqual(assessment(m, stop=False), "invalidated")
            self.assertEqual(assessment(m, stop=True), "halted")

    def test_rejects_non_fixture_coordinates(self):
        for bad in (False, 1.0, "2", -1, 8):
            for pair in ((bad, 0), (0, bad)):
                with self.assertRaises(ValueError):
                    decision.observe_pair(*pair, stop=False)
