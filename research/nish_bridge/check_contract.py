"""Optional interoperability check against a separate Unity Core V1 checkout."""
import tempfile
from pathlib import Path
from unittest import TestCase

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from research.unity_core_v1.contract import Envelope, assessment, reference_relation

from .bridge import Bridge, SAMPLES, rank


def run():
    check = TestCase()
    with tempfile.TemporaryDirectory() as temp:
        issuer = Ed25519PrivateKey.generate()
        worker = Ed25519PrivateKey.generate()
        bridge = Bridge(Path(temp) / "ledger.db", issuer, clock=lambda: 100)
        grant = bridge.enroll(worker.public_key(), owner_opt_in=True, seconds=120)
        for seed in SAMPLES:
            task = bridge.issue(grant, seed)
            reply = rank(task, issuer.public_key(), worker, clock=lambda: 100)
            check.assertEqual(bridge.receive(reply), "accepted")
        messages = [Envelope.read(w) for w in bridge.observations(stop=False)]
        check.assertEqual([e.sequence for e in messages], [0, 1, 2])
        for event in messages:
            check.assertEqual(assessment(event, stop=False), "observation_only")
            check.assertEqual(assessment(event, stop=True), "halted")
            check.assertEqual(reference_relation(event, Envelope.read(event.wire())),
                              "shared_or_replayed")
        print("PASS: 3 offline observations, stop gates and replay labels verified")


if __name__ == "__main__":
    run()
