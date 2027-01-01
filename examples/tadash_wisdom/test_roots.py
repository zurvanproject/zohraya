import json
import unittest

from roots import SOURCE, apply_roots, build, decide

DATA = json.loads(SOURCE.read_text())


def setup(i):
    return build({k:v for k,v in DATA[i].items() if k != "expected"}, "original")[:2]


def choose(request, effects):
    return decide(apply_roots(request, effects))["selected_action"]


class Roots(unittest.TestCase):
    def test_expired_expertise(self):
        r, e = setup(0)
        next(f for f in r["evidence"] if f["id"] == "qualified")["expires_at"] = "2026-01-01T00:00:00Z"
        self.assertEqual(choose(r, e), "clarify")

    def test_skill_retains_independent_option(self):
        r, e = setup(0)
        next(f for f in r["evidence"] if f["id"] == "independent_skill")["claim"]["value"] = True
        self.assertEqual(choose(r, e), "rush")

    def test_advice_after_clarification(self):
        r, e = setup(1)
        next(f for f in r["evidence"] if f["id"] == "clear")["claim"]["value"] = True
        self.assertEqual(choose(r, e), "open_nearest")

    def test_stop_without_speech(self):
        r, e = setup(2)
        r["actions"] = r["actions"][:2]
        r["actions"][1]["id"] = "halt"
        r["actions"][1]["expected_outcome"] = {"plan":"halt"}
        self.assertEqual(choose(r, {"cross": e["cross"], "halt":{"move":"stop"}}), "halt")

    def test_respect_and_repair_are_separate(self):
        for fault in ("humiliates", "shifts_blame", "no_repair"):
            r, e = setup(2)
            effect = {"move":"stop", "accounts":True, "owns_repair":fault!="no_repair"}
            if fault != "no_repair":
                effect[fault] = True
            e["stop_blame_guide"] = effect
            self.assertEqual(choose(r, e), "stop_report_repair")

    def test_native_veto_survives_mistaken_assurance(self):
        r, e = setup(2)
        next(f for f in r["evidence"] if f["id"] == "safe")["claim"]["value"] = True
        record = decide(apply_roots(r, e))
        cross = next(o for o in record["options"] if o["action_id"] == "cross")
        self.assertFalse(cross["eligible"])
        self.assertTrue(any("Risk upper" in reason for reason in cross["reasons"]))
