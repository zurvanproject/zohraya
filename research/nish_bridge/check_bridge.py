"""Run from the repository root with python -m research.nish_bridge.check_bridge."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from threading import Barrier
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .bridge import Bridge, REPLY, SAMPLES, SIG, TTL, rank, signed, unpack


class CheckBridge(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "ledger.db"
        self.now = 100
        self.issuer = Ed25519PrivateKey.generate()
        self.worker = Ed25519PrivateKey.generate()
        self.other = Ed25519PrivateKey.generate()
        self.bridge = self.reopen()
        self.grant = self.enroll()

    def reopen(self):
        return Bridge(self.path, self.issuer, clock=lambda: self.now)

    def enroll(self):
        return self.bridge.enroll(self.worker.public_key(), owner_opt_in=True, seconds=180)

    def answer(self, task):
        return rank(task, self.issuer.public_key(), self.worker, clock=lambda: self.now)

    def empty(self):
        self.assertEqual(self.bridge.credits(self.grant), 0)
        self.assertEqual(self.bridge.observations(stop=False), [])

    def check_boundary(self, seed):
        with self.assertRaisesRegex(ValueError, "consent"):
            self.bridge.enroll(self.other.public_key(), owner_opt_in=False, seconds=10)
        with self.assertRaisesRegex(ValueError, "fixture"):
            self.bridge.issue(self.grant, b"private input")
        task = self.bridge.issue(self.grant, seed)
        with self.assertRaisesRegex(ValueError, "busy"):
            self.bridge.issue(self.grant, seed)
        with self.assertRaises(InvalidSignature):
            self.answer(task[:-1] + bytes([task[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "scope"):
            rank(task, self.issuer.public_key(), self.other, clock=lambda: self.now)
        body = self.answer(task)[:-SIG]
        for frame in (signed(body + b'{"command":"write_memory"}', self.worker),
                      signed(b"BAD!" + body[4:], self.worker), b"", b"x" * 4096):
            self.assertEqual(self.bridge.receive(frame), "format")
        self.assertEqual(self.bridge.receive(signed(body, self.other)), "signature")
        self.empty()

    def check_verification(self, seed):
        task = self.bridge.issue(self.grant, seed)
        reply = self.answer(task)
        digest, order = unpack(reply, REPLY, b"NRS1")
        self.assertEqual(digest, sha256(task).digest())
        for wrong, reason in [(order[::-1], "incorrect"), (bytes(15), "permutation"),
                              (bytes([255])*15, "permutation")]:
            frame = signed(REPLY.pack(b"NRS1", digest, wrong), self.worker)
            self.assertEqual(self.bridge.receive(frame), reason)
        self.empty()
        self.now += TTL
        self.assertEqual(self.bridge.receive(reply), "expired")
        with self.assertRaisesRegex(ValueError, "deadline"):
            self.answer(task)
        fresh = self.answer(self.bridge.issue(self.grant, seed))
        self.bridge.revoke(self.grant)
        with self.assertRaisesRegex(ValueError, "inactive"):
            self.bridge.issue(self.grant, seed)
        self.enroll()
        self.assertEqual(self.reopen().receive(fresh), "revoked")
        self.empty()

    def check_replay(self, seed):
        task = self.bridge.issue(self.grant, seed)
        reply = self.answer(task)
        gate = Barrier(3)

        def submit(_):
            bridge = self.reopen()
            gate.wait(timeout=10)
            return bridge.receive(reply)

        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertCountEqual(pool.map(submit, range(3)), ["accepted", "replay", "replay"])
        restarted = self.reopen()
        self.assertEqual(restarted.receive(reply), "replay")
        self.assertEqual(restarted.credits(self.grant), 1)
        self.assertEqual(restarted.observations(), [])
        self.assertEqual(restarted.observations(stop=0), [])
        wire, = restarted.observations(stop=False)
        observation = json.loads(wire)
        self.assertEqual(observation["event_id"], sha256(task).hexdigest())
        self.assertEqual(observation["mode"], "offline_fixture")
        self.assertEqual(observation["evidence_root"], f"rank-v1-{seed}")
        restarted.revoke(self.grant)
        self.assertEqual(restarted.observations(stop=False), [])
        self.assertEqual(restarted.credits(self.grant), 1)


def suite():
    tests = unittest.TestSuite()
    for seed in SAMPLES:
        for scenario in ("boundary", "verification", "replay"):
            name = f"test_{scenario}_{seed}"

            def run(self, case=scenario, sample=seed):
                getattr(self, "check_" + case)(sample)

            setattr(CheckBridge, name, run)
            tests.addTest(CheckBridge(name))
    return tests


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(suite())
    raise SystemExit(0 if result.wasSuccessful() else 1)
