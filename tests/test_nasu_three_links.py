"""Offline regression: no credentials, model API, or live journals."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from examples.nasuraya_zurvan_profile import session, moltbook_probe


class Reply(io.BytesIO):
    status = 200
    def __init__(self, value):
        super().__init__(json.dumps(value).encode())


class FakeMoltbook:
    def __init__(self, name="Nasuraya", claimed="claimed"):
        self.calls = []
        self.name = name
        self.claimed = claimed

    def open(self, request, timeout):
        self.calls.append((request.full_url, request.get_method(), timeout))
        if request.get_header("Authorization") != "Bearer synthetic-key":
            raise AssertionError("incorrect_auth_header")
        if request.full_url.endswith("/agents/me"):
            return Reply({"agent": {"name": self.name, "private": "do-not-export"}})
        if request.full_url.endswith("/agents/status"):
            return Reply({"status": self.claimed})
        raise AssertionError("unexpected_endpoint")


class ThreeLinksTests(unittest.TestCase):
    def test_pinned_profile_with_actual_cold_journal(self):
        result = session.check_memory(session.load_system())
        self.assertTrue(result["historical_source_sessions_preserved"])
        self.assertTrue(result["profile_bound_to_each_turn"])
        self.assertTrue(result["failed_turn_rolled_back"])
        self.assertEqual(result["real_model_calls"], 0)

    def test_authenticated_probe_contract_no_private_output(self):
        fake = FakeMoltbook()
        result = moltbook_probe.probe("synthetic-key", fake)
        self.assertTrue(result["authenticated"])
        self.assertTrue(result["claimed"])
        self.assertFalse(result["published"])
        self.assertEqual(fake.calls, [
            (moltbook_probe.BASE + "/agents/me", "GET", 12),
            (moltbook_probe.BASE + "/agents/status", "GET", 12)])
        self.assertNotIn("do-not-export", json.dumps(result))
        self.assertNotIn("synthetic-key", json.dumps(result))

    def test_other_identity_stops_before_second_request(self):
        fake = FakeMoltbook(name="other")
        with self.assertRaisesRegex(ValueError, "unexpected_agent_identity"):
            moltbook_probe.probe("synthetic-key", fake)
        self.assertEqual(len(fake.calls), 1)

    def test_pending_claim_is_not_claimed(self):
        fake = FakeMoltbook(claimed="pending_claim")
        self.assertFalse(moltbook_probe.probe("synthetic-key", fake)["claimed"])

    def test_no_redirect_or_header_injection(self):
        self.assertIsNone(moltbook_probe.NoRedirect().redirect_request(
            None, None, 302, "", {}, "https://example.invalid"))
        with self.assertRaisesRegex(ValueError, "invalid_key"):
            moltbook_probe.probe("bad\nkey", FakeMoltbook())

    def test_actual_synthetic_body_to_dios_to_body(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "episode"
            proc = subprocess.run([sys.executable, "-B", "-m", "examples.nasuraya_body_loop",
                                   "dios-rehearsal", "--output-dir", str(target)],
                                  cwd=root, capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])
            result = json.loads((target / "summary.json").read_text())
            self.assertEqual(result["before"]["actual_action"], "protect")
            self.assertEqual(result["recovered_review"]["evidence_review"]["decision"], "B")
            self.assertEqual(result["after"]["actual_action"], "observe")
            self.assertEqual(result["body_status"]["completed_cycles"], 2)
            self.assertFalse(result["real_body_actuation"])


if __name__ == "__main__":
    unittest.main()
