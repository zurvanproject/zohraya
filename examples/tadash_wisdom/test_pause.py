"""Boundary and counterfactual tests for the two opt-in checks."""
import hashlib
import json
from pathlib import Path
import unittest

from pause import SOURCE, build, decide, prepare

CASES = {case["id"]:case for case in json.loads(SOURCE.read_text())}


def trial(name, **changes):
    r, effects, _ = build(CASES[name], "original")
    for e in r["evidence"]:
        key = e["claim"]["key"]
        if key in changes:
            e["claim"]["value"] = changes.pop(key)
        e.update(source_ref="synthetic:test_pause.py",locator=name+"/"+key,
                 source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if changes:
        raise ValueError("Check fixture fields")
    return r, effects


def select(r, effects):
    return decide(prepare(r,effects,{18,19}))["selected_action"]


class Pause(unittest.TestCase):
    def test_objection_resolved(self):
        self.assertEqual(select(*trial("second_witness",objection_checked=True)), "send_caravan")

    def test_insufficient_basis_to_test(self):
        for key in ("trial_permitted","sample_safe","objection_checked"):
            self.assertEqual(select(*trial("dyebath",**{key:False})), "request_review")
        for key in ("bounded","review_planned"):
            r, e = trial("dyebath")
            e["test_thread"][key] = False
            self.assertEqual(select(r,e),"request_review")

    def test_conflicting_clearance(self):
        r, e = trial("after_test")
        r["evidence"].append(dict(r["evidence"][0],id="second",claim={"key":"cleared","value":False}))
        self.assertNotEqual(select(r,e),"dye_roll")

    def test_native_risk_gate(self):
        r, e = trial("after_test")
        r["actions"][0]["score"]["consequences"][0]["harm"] = 1.
        self.assertNotEqual(select(r,e),"dye_roll")

    def test_no_extension_for_labels_only(self):
        self.assertEqual(select(*trial("letters",urgent_labels=1000,covered=False)), "check_coverage")

    def test_review_required_within_budget(self):
        r, e = trial("rising_water")
        e["cover_then_review"]["review_planned"] = False
        self.assertEqual(select(r,e),"coordinate_relief")

    def test_handover_before_limit(self):
        self.assertEqual(select(*trial("rising_water",covered=True)), "return_to_workshop")

    def test_no_relief_at_limit(self):
        self.assertEqual(select(*trial("relief",covered=False)), "coordinate_relief")

    def test_duration_limits(self):
        for m in (-1,0,16,False,None,1.2):
            r, e = trial("rising_water")
            e["cover_then_review"]["minutes"] = m
            self.assertEqual(select(r,e),"coordinate_relief")

    def test_ambiguous_or_expired_limit(self):
        r, e = trial("rising_water")
        budget = next(x for x in r["evidence"] if x["id"]=="limit")
        extra = dict(budget,id="second",claim={"key":"limit","value":100})
        r["evidence"].append(extra)
        self.assertEqual(select(r,e),"coordinate_relief")
        r["evidence"].pop()
        budget["expires_at"] = "2026-01-01T12:00:00Z"
        self.assertEqual(select(r,e),"coordinate_relief")

    def test_inferred_handover(self):
        r, e = trial("relief")
        next(x for x in r["evidence"] if x["id"]=="covered")["kind"]="inference"
        self.assertEqual(select(r,e),"coordinate_relief")

    def test_missing_effect(self):
        r, e = trial("rising_water")
        del e["cover_then_review"]["minutes"]
        with self.assertRaises(ValueError):
            select(r,e)
