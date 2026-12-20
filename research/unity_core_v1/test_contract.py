"""Local-only experiment: replayed, copied and distinct-labelled Workspace reports."""
import hashlib
from inspect import getfile
from pathlib import Path
from collections import Counter
from dataclasses import replace
from random import Random
import unittest

from .contract import (Envelope, MODULES, Observation, WORKSPACE_REV, assessment,
                       from_workspace, invalidate, reference_relation)

SEEDS = (261219103, 261219211, 261219347)


def sample(i=0, value=1):
    o = Observation(str(i), "surface_A", value, "fixture_probe", i,
                    i / 8, f"upstream:{i}", importance=0.99)
    return from_workspace(o, instance="lab-A", clock="synthetic:epoch-1",
                          falsifier="independent fixture label disagrees")


def experiment(seed):
    r = Random(seed)
    counts = Counter()
    for i in range(120):
        e = sample(i, r.randrange(2))
        case = r.choice(("copy", "replay", "distinct", "unknown"))
        peer = replace(e, module="Mirror", event_id=f"mirror:{i}")
        if case == "replay":
            peer = e
        elif case in ("distinct", "unknown"):
            peer = replace(peer, evidence_root=f"other:{i}" if case == "distinct" else None,
                           binary_value=r.randrange(2))
        expected = "shared_or_replayed" if case in ("copy", "replay") else "independence_unverified"
        decoded = Envelope.read(peer.wire())
        if (decoded != peer or reference_relation(e, decoded) != expected
                or assessment(decoded, stop=True) != "halted"):
            raise AssertionError((seed, i, case))
        counts[case] += 1
    return dict(sorted(counts.items()))


class Regression(unittest.TestCase):
    def test_workspace_revision(self):
        source = Path(getfile(Observation)).read_bytes().replace(b"\r\n", b"\n")
        header = f"blob {len(source)}\0".encode()
        self.assertEqual(hashlib.sha1(header + source).hexdigest(), WORKSPACE_REV)

    def test_real_workspace_projection(self):
        e = sample(8, 0)
        self.assertEqual((e.key, e.clock, e.sampled_s, e.sequence, e.binary_value,
                          e.uncertainty, e.source_revision, e.evidence_root),
                         (("Workspace", "lab-A", "fixture_probe", "8"),
                          "synthetic:epoch-1", 1., 8, 0, None, WORKSPACE_REV, "upstream:8"))
        self.assertEqual(len(MODULES), 10)
        for module in MODULES:
            other = replace(e, module=module)
            self.assertEqual(Envelope.read(other.wire()), other)

    def test_independent_stop_and_invalidation(self):
        e = sample()
        invalid = invalidate(e, "fixture:counterexample:3")
        self.assertEqual(Envelope.read(invalid.wire()).invalidation_ref, invalid.invalidation_ref)
        self.assertEqual(assessment(invalid, stop=False), "invalidated")
        for stop in (True, None, 0, "false"):
            self.assertEqual(assessment(invalid, stop=stop), "halted")
        with self.assertRaises(ValueError):
            invalidate(invalid, "replacement")
        self.assertEqual(assessment(e, stop=False), "observation_only")

    def test_moltbook_fixture_is_inert(self):
        # Only a made-up public binary signal, never a URL, account or command.
        e = replace(sample(), module="Atmosphere", stream="moltbook:fixture",
                    source_revision="handwritten-fixture:v1", mode="public_untrusted_fixture",
                    evidence_root=None)
        self.assertEqual(assessment(Envelope.read(e.wire()), stop=False), "observation_only")
        with self.assertRaises(ValueError):
            replace(e, mode="live")

    def test_reject_invalid_wire(self):
        e = sample()
        for kwargs in ({"version": "2"}, {"uncertainty": float("nan")}, {"sequence": True},
                       {"clock": ""}, {"sampled_s": -1}, {"binary_value": False}):
            with self.assertRaises(ValueError):
                replace(e, **kwargs)
        with self.assertRaises(ValueError):
            Envelope.read('{"clock":"other",' + e.wire()[1:])

    def test_seeded_controls(self):
        for seed in SEEDS:
            counts = experiment(seed)
            self.assertEqual(set(counts), {"copy", "replay", "distinct", "unknown"})
            self.assertEqual(sum(counts.values()), 120)


if __name__ == "__main__":
    for seed in SEEDS:
        print(seed, experiment(seed))
    unittest.main()
