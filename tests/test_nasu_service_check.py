import unittest
from unittest.mock import patch
from tools import nasu_service_check as c


class Check(unittest.TestCase):
    def test_scenarios(self):
        failed = dict(LoadState="loaded", ActiveState="failed", Type="oneshot",
                      Restart="no", InvocationID="a"*32, ExecMainStartTimestampMonotonic="1")
        for unit, log, probe, retry, count in [
            (c.M, "HTTP 403 timeout", "ok", True, 0),
            (c.M, "HTTP 429 timeout", "ok", True, 0),
            (c.M, "timeout", "403", True, 0),
            (c.M, "timeout", "ok", False, 0),
            (c.M, "timeout", "ok", True, 1),
            (c.Z, "LOCAL_INFERENCE_FAILED", "ok", True, 0),
            (c.Z, "connection refused", "empty", True, 0),
            (c.Z, "connection refused", "ok", True, 1),
            ("other.service", "timeout", "ok", True, 0)]:
            with self.subTest(unit=unit, log=log), patch.object(c, "state", return_value=failed), \
                    patch.object(c, "run", return_value=log), patch.object(c, "check", return_value=probe), \
                    patch.object(c.subprocess, "run") as start, patch("builtins.print"):
                c.inspect(unit, retry)
                self.assertEqual(start.call_count, count)
                if count:
                    self.assertEqual(start.call_args.args[0], ["systemctl", "start", unit])

    def test_missing_invocation(self):
        self.assertEqual(c.reason({}), "unknown")

    def test_active(self):
        self.assertFalse(c.eligible(c.M, {"ActiveState": "active"}, "transient", "ok"))
