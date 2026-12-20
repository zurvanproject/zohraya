"""Run offline with python3 -m research.nish_bridge.check_seed."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .bridge import SAMPLES, rank
from .seed import ACCEPT, CANCEL, SeedBridge, consent, review


class SeedCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "seed.db"
        self.now = 100
        self.clock = lambda: self.now
        self.issuer, self.owner, self.node = (Ed25519PrivateKey.generate() for _ in range(3))
        self.pub = self.issuer.public_key()
        self.worker = self.node.public_key()
        self.bridge = self.reopen()

    def reopen(self):
        return SeedBridge(self.path, self.issuer, clock=self.clock)

    def offer(self, sample, requested=True):
        return self.bridge.invite(self.owner.public_key(), self.worker, sample,
                                  requested=requested, seconds=100)

    def approve(self, offer, agree=True):
        return consent(offer, self.pub, self.owner, self.worker, agree=agree, clock=self.clock)

    def reply(self, task):
        return rank(task, self.pub, self.node, clock=self.clock)

    def check_consent(self, sample):
        b = self.bridge
        with self.assertRaises(ValueError):
            b.enroll(self.worker, owner_opt_in=True, seconds=60)
        for flag in (1, False, None):
            with self.assertRaises(ValueError):
                self.offer(sample, flag)
        offer = self.offer(sample)
        terms = review(offer, self.pub, self.owner.public_key(), self.worker, clock=self.clock)
        self.assertEqual((terms["jobs"], terms["sample"], terms["expires_at"]), (1, sample, 200))
        with self.assertRaises(ValueError):
            self.approve(offer, 1)
        with self.assertRaises(InvalidSignature):
            b.accept(offer, self.node.sign(ACCEPT + offer))
        with self.assertRaises(InvalidSignature):
            b.accept(self.offer(sample), self.approve(offer))
        with self.assertRaises(ValueError):
            b.accept(offer + b"x", self.approve(offer))
        with self.assertRaises(ValueError):
            SeedBridge(self.path, self.owner)
        self.assertEqual(b.available(sample), [])
        signature = self.approve(offer)
        b.withdraw(offer, self.owner.sign(CANCEL + offer))
        with self.assertRaises(ValueError):
            self.reopen().accept(offer, signature)
        self.assertEqual(b.available(sample), [])

    def check_budget(self, sample):
        offer = self.offer(sample)
        sig = self.approve(offer)

        def try_accept(_):
            try:
                return self.bridge.accept(offer, sig)
            except ValueError as exc:
                self.assertEqual(str(exc), "unavailable")
                return None

        with ThreadPoolExecutor(3) as pool:
            ticket, = filter(None, pool.map(try_accept, range(3)))
        b = self.reopen()
        self.assertEqual(b.available(sample), [ticket])
        other = next(s for s in SAMPLES if s != sample)
        self.assertEqual(b.available(other), [])
        with self.assertRaisesRegex(ValueError, "scope"):
            b.issue(ticket, other)
        answer = self.reply(b.issue(ticket, sample))
        self.assertEqual(b.available(sample), [])
        self.assertEqual(b.receive(answer), "accepted")
        self.assertEqual(b.receive(answer), "replay")
        with self.assertRaisesRegex(ValueError, "budget"):
            self.reopen().issue(ticket, sample)
        self.assertEqual(b.credits(ticket), 1)
        self.assertEqual(b.observations(), [])
        self.assertEqual(len(b.observations(stop=False)), 1)
        b.withdraw(offer, self.owner.sign(CANCEL + offer))
        self.assertEqual(b.observations(stop=False), [])
        self.assertEqual(b.credits(ticket), 1)

    def check_stop(self, sample):
        b = self.bridge
        offer = self.offer(sample)
        sig = self.approve(offer)
        ticket = b.accept(offer, sig)
        answer = self.reply(b.issue(ticket, sample))
        with self.assertRaises(InvalidSignature):
            b.withdraw(offer, sig)
        b.withdraw(offer, self.owner.sign(CANCEL + offer))
        self.assertEqual(self.reopen().receive(answer), "revoked")
        self.assertEqual(b.credits(ticket), 0)
        with self.assertRaises(ValueError):
            b.accept(offer, sig)
        pending = self.offer(sample)
        pending_sig = self.approve(pending)
        fresh = self.offer(sample)
        second = b.accept(fresh, self.approve(fresh))
        self.now = 199
        late = self.reply(b.issue(second, sample))
        self.now = 200
        self.assertEqual(b.receive(late), "expired")
        with self.assertRaisesRegex(ValueError, "deadline"):
            b.accept(pending, pending_sig)
        self.assertEqual(b.available(sample), [])
        self.assertEqual(b.credits(second), 0)


for scenario in ("consent", "budget", "stop"):
    for seed in SAMPLES:
        def run(self, case=scenario, sample=seed):
            getattr(self, "check_" + case)(sample)
        setattr(SeedCases, f"test_{scenario}_{seed}", run)


if __name__ == "__main__":
    unittest.main(verbosity=2)
