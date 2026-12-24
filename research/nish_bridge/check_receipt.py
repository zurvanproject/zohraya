"""Three fixtures per scenario. Only temporary ledgers and local sockets."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from importlib.util import find_spec
import socket
import sqlite3
import time
import unittest

from . import check_channel
from .bridge import SAMPLES, TTL, rank
from .receipt import Status, ask_status, lookup, refresh_local, serve_status
from .seed import CANCEL, SeedBridge


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        env = self.env = check_channel.Transport()
        self.addCleanup(env.doCleanups)
        env.setUp()
        self.now = int(time.time())
        self.reopen()

    def reopen(self):
        env = self.env
        env.bridge = SeedBridge(env.bridge.path, env.issuer, clock=lambda: self.now)

    def inspect(self):
        env = self.env
        with closing(sqlite3.connect(env.bridge.path)) as db:
            return tuple(db.iterdump())

    def ask(self):
        env = self.env
        before = self.inspect()
        controller, worker = socket.socketpair()
        with controller, worker, ThreadPoolExecutor(1) as pool:
            result = pool.submit(serve_status, controller, env.server, env.worker,
                                 env.bridge, stop=False)
            status = ask_status(worker, env.client, env.host, hostname="localhost",
                                coordinator=env.issuer.public_key(), ticket=env.ticket, stop=False)
            self.assertIs(status, result.result(timeout=6))
        self.assertEqual(self.inspect(), before)
        return status

    def lifecycle(self, sample):
        env = self.env
        env.prepare(sample)
        self.assertIsNone(lookup(env.bridge, env.worker, env.ticket))
        self.assertIsNone(ask_status(None, None, None, hostname=None,
                                     coordinator=None, ticket=None, stop=None))
        self.assertIsNone(serve_status(None, None, None, None, stop=0))
        self.assertIs(self.ask(), Status.READY)
        other = replace(env.worker, public_key=env.host.public_key)
        self.assertIs(lookup(env.bridge, other, env.ticket, stop=False), Status.UNAVAILABLE)
        self.assertEqual(env.exchange(env.worker), "accepted")
        self.reopen()
        # The task lifetime ends before the grant, but its receipt remains.
        self.now += TTL
        self.assertIs(self.ask(), Status.ACCEPTED)
        self.assertIs(self.ask(), Status.ACCEPTED)
        self.assertEqual(env.bridge.credits(env.ticket), 1)
        self.now += 40
        self.assertIs(self.ask(), Status.UNAVAILABLE)
        self.assertEqual(env.bridge.credits(env.ticket), 1)

    def interruption(self, sample):
        env = self.env
        env.prepare(sample)
        task = env.bridge.issue(env.ticket, sample)
        reply = rank(task, env.issuer.public_key(), env.node, clock=lambda: self.now)
        # Simulate a reply lost before receive(). Do not retry the job.
        self.reopen()
        self.assertIs(self.ask(), Status.PENDING)
        self.now += TTL
        self.assertIs(self.ask(), Status.TIMED_OUT)
        self.assertEqual(env.bridge.receive(reply), "expired")
        with self.assertRaises(ValueError):
            env.bridge.issue(env.ticket, sample)
        self.assertEqual(env.bridge.credits(env.ticket), 0)

    def withdrawal(self, sample):
        from research.unity_core_v1.contract import assessment
        from research.unity_core_v1.replay import observations

        env = self.env
        env.prepare(sample)
        self.assertEqual(env.exchange(env.worker), "accepted")
        self.assertEqual(refresh_local(None, None), ())
        original = refresh_local(env.bridge, [], stop=False)
        self.assertEqual(len(original), 1)
        self.assertEqual(assessment(original[0], stop=False), "observation_only")
        cached = [original[0].wire()]
        env.bridge.withdraw(env.offer, env.owner.sign(CANCEL + env.offer))
        self.reopen()
        self.assertIs(self.ask(), Status.UNAVAILABLE)
        self.assertEqual(env.bridge.credits(env.ticket), 1)
        self.assertEqual(env.bridge.observations(stop=False), [])
        marked = refresh_local(env.bridge, cached + cached, stop=False)
        self.assertEqual(len(marked), 1)
        self.assertEqual(assessment(marked[0], stop=False), "invalidated")
        self.assertEqual(marked[0].key, original[0].key)
        for delivery in (cached + [marked[0].wire()], [marked[0].wire()] + cached):
            self.assertEqual(observations(delivery, stop=False), marked)
            self.assertEqual(refresh_local(env.bridge, delivery, stop=False), marked)


for scenario in ("lifecycle", "interruption", "withdrawal"):
    for seed in SAMPLES:
        def run(self, name=scenario, sample=seed):
            getattr(self, name)(sample)
        if scenario == "withdrawal" and not find_spec("research.unity_core_v1"):
            run = unittest.skip("requires PR 320 overlay")(run)
        setattr(ReceiptTests, f"test_{scenario}_{seed}", run)


if __name__ == "__main__":
    unittest.main(verbosity=2)
