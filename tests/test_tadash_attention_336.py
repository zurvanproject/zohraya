import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ops import tadash_attention_336 as m
from tools import nasu_live_integration as live

NOW = dt.datetime(2027, 1, 1, 9, 15, tzinfo=dt.timezone.utc)


class Attention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        runtime = Path(__file__).resolve().parents[1] / 'runtimes/tadash_body'
        m.sources(lambda p: (runtime / p).read_bytes(), cls.work)
        cls.addClassCleanup(setattr, sys, 'path', sys.path.copy())
        sys.path.insert(0, str(cls.work))

    def test_integration(self):
        # The real observer reads a new empty home. Its journal must not be changed by review.
        home, state = self.work / 'home', self.work / 'journal'
        home.mkdir()
        with patch.object(live.os, 'geteuid', return_value=1000):
            live.run(home, state, NOW)
            snapshot = live.status(state)
        db = state / live.DATABASE
        before = db.read_bytes()
        result = m.assess(snapshot, NOW, self.work)
        self.assertEqual('expanded', result['mode'])
        self.assertEqual('observation_only', result['claim'])
        self.assertEqual(db.read_bytes(), before)

    def test_neutral_and_invalid(self):
        states = dict.fromkeys(('cognition','feedback','frontier','continuity'), 'verified_history')
        states['awake'] = 'structural_only'
        for bad in [False, True]:
            if bad:
                states['frontier'] = 'invalid'
            snapshot = dict(status='ok', records=7, latest=dict(
                hour='2027-01-01T09:00Z', states=states, local_checks_passed=not bad))
            with tempfile.TemporaryDirectory() as temp:
                result = m.assess(snapshot, NOW, Path(temp))
                self.assertEqual(result['mode'], 'narrow' if bad else 'balanced')
                self.assertEqual(result['claim'], 'observation_only' if bad else 'local_checks_passed')
            with self.assertRaisesRegex(RuntimeError, 'stale'):
                m.assess(snapshot, NOW + dt.timedelta(hours=1), self.work)

    def test_reject_bad_pin(self):
        with self.assertRaisesRegex(RuntimeError, 'unexpected_manifest'):
            m.sources(lambda _: b'{}', self.work)


class Installation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.release = Path(tmp.name) / 'release'
        self.drop = Path(tmp.name) / 'test.d/86-test.conf'
        def system(*args):
            if 'ExecStartPost' in args:
                return str(self.release / 'review.py')
            return 'success'
        for name, value in [('trusted', lambda _: None), ('system', system), ('DROP', self.drop),
                            ('check_service', lambda: None)]:
            p = patch.object(m, name, value)
            p.start()
            self.addCleanup(p.stop)

    def simulate(self, repeat):
        import json
        count = 0

        def command(*args):
            nonlocal count
            if '-n' in args:
                return b'{"__CURSOR":"here"}'
            count += 1
            iid = '%032x' % (1 if repeat else count)
            receipt = dict(invocation=iid, ok=True, zero_control=True, revision=m.COMMIT, mode='balanced',
                           claim='local_checks_passed')
            return json.dumps(dict(_SYSTEMD_INVOCATION_ID=iid,
                                   MESSAGE=m.MARK + json.dumps(receipt))).encode()

        with patch.object(m, 'execute', command):
            m.apply(self.release)
        self.assertEqual(count, 3)

    def test_distinct_and_idempotent(self):
        self.simulate(False)
        self.simulate(False)
        self.assertEqual(self.drop.read_bytes(), m.settings(self.release))

    def test_repeated_receipt_rolls_back(self):
        with self.assertRaisesRegex(RuntimeError, 'invalid_receipt'):
            self.simulate(True)
        self.assertFalse(self.drop.exists())

    def test_preserve_other_config(self):
        self.drop.parent.mkdir()
        self.drop.write_bytes(b'other')
        with self.assertRaisesRegex(RuntimeError, 'conflict'):
            self.simulate(False)
        self.assertEqual(self.drop.read_bytes(), b'other')
