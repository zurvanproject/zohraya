"""Boundary tests for the declared assistance contract."""
import hashlib
import json
from pathlib import Path
import unittest

from fellow import SOURCE, build, decide, prepare

CASES = {case["id"]:case for case in json.loads(SOURCE.read_text())}


def trial(name, **changes):
    r, effects, _ = build(CASES[name], "original")
    for e in r["evidence"]:
        key = e["claim"]["key"]
        if key in changes:
            e["claim"]["value"] = changes.pop(key)
        e.update(source_ref="synthetic:test_fellow.py",locator=name+"/"+key,
                 source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if changes:
        raise ValueError("Check fixture field names")
    return r, effects


def select(r, effects):
    return decide(prepare(r,effects,True))["selected_action"]


class Fellow(unittest.TestCase):
    def test_training_is_conditional(self):
        for key in ("likely_need","practice_available","practice_allowed"):
            self.assertEqual(select(*trial("before_snow",**{key:False})), "defer_training")

    def test_live_need_preempts_training(self):
        self.assertEqual(select(*trial("before_snow",need_now=True)), "check_availability")

    def test_each_condition_limits_direct_assistance(self):
        for key in ("competent","permitted","available","safe"):
            self.assertEqual(select(*trial("message",**{key:False})), "find_another_translator")

    def test_handover_needs_confirmation(self):
        for key in ("specialist_ready","handover_allowed","accepted"):
            self.assertEqual(select(*trial("repair",**{key:False})), "seek_qualified_help")

    def test_inference_cannot_replace_acceptance(self):
        r, e = trial("repair")
        next(x for x in r["evidence"] if x["id"]=="accepted")["kind"]="inference"
        self.assertEqual(select(r,e),"seek_qualified_help")

    def test_conflicting_confirmation(self):
        r, e = trial("repair")
        r["evidence"].append(dict(r["evidence"][0],id="second",claim={"key":"accepted","value":False}))
        self.assertEqual(select(r,e),"seek_qualified_help")

    def test_expired_permission(self):
        r, e = trial("message")
        next(x for x in r["evidence"] if x["id"]=="permitted")["expires_at"]="2026-01-01T12:00:00Z"
        self.assertEqual(select(r,e),"find_another_translator")

    def test_native_risk_gate(self):
        r, e = trial("message")
        r["actions"][1]["score"]["consequences"][0]["harm"]=1.
        self.assertEqual(select(r,e),"find_another_translator")

    def test_no_eligible_action(self):
        r, e = trial("repair",accepted=False)
        r["actions"].pop()
        del e["seek_qualified_help"]
        self.assertIsNone(select(r,e))

    def test_undeclared_move(self):
        r, e = trial("message")
        e["translate_message"] = {}
        with self.assertRaises(ValueError):
            select(r,e)
