"""Counterexamples to check the scope of the two rules."""
import hashlib
import json
from pathlib import Path
import unittest

from stewardship import SOURCE, build, decide, prepare

CASES = {case["id"]:case for case in json.loads(SOURCE.read_text())}


def trial(name, **changes):
    r, effects, _ = build(CASES[name], "original")
    for e in r["evidence"]:
        key = e["claim"]["key"]
        if key in changes:
            e["claim"]["value"] = changes.pop(key)
        e.update(source_ref="synthetic:test_stewardship.py",locator=name+"/"+key,
                 source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if changes:
        raise ValueError("Check fixture field names")
    return r, effects


def select(r, effects):
    return decide(prepare(r,effects,{16,17}))["selected_action"]


class Stewardship(unittest.TestCase):
    def test_confirm_handover_first(self):
        self.assertEqual(select(*trial("river",covered=False)), "confirm_handover")

    def test_grief_does_not_determine_choice(self):
        self.assertEqual(select(*trial("mourning",preference="play")), "play_to_cheer_up")

    def test_conflicting_preferences(self):
        r, e = trial("mourning")
        r["evidence"].append(dict(r["evidence"][0],id="second",claim={"key":"preference","value":"work"}))
        self.assertEqual(select(r,e),"ask_preference")

    def test_expired_preference(self):
        r, e = trial("garden")
        r["evidence"][0]["expires_at"] = "2026-01-01T12:00:00Z"
        self.assertEqual(select(r,e),"ask_preference")

    def test_no_forced_participation(self):
        for key in ["free_exit","consent","wishes_to_talk"]:
            self.assertEqual(select(*trial("dissent",**{key:False})), "check_facts")

    def test_free_exit_needs_no_declaration(self):
        r, e = trial("departure")
        r["evidence"].clear()
        self.assertEqual(select(r,e),"leave_freely")

    def test_each_condition_limits_intervention(self):
        for key in ["authorized","review_available","ongoing_harm"]:
            self.assertEqual(select(*trial("sluice",**{key:False})), "alert_responsible_team")
        for key in ["targeted","temporary","review"]:
            r, e = trial("sluice")
            e["reduce_flow_with_review"][key] = False
            self.assertEqual(select(r,e),"alert_responsible_team")

    def test_risk_veto_not_bypassed(self):
        r, e = trial("sluice")
        r["actions"][2]["score"]["consequences"][0]["harm"] = 1.
        self.assertEqual(select(r,e),"alert_responsible_team")

    def test_unclassified_or_incomplete_action(self):
        r, e = trial("sluice")
        del e["reduce_flow_with_review"]["review"]
        with self.assertRaises(ValueError):
            select(r,e)
        r, e = trial("dissent")
        del e["hear_objection"]["bind"]
        with self.assertRaises(ValueError):
            select(r,e)
