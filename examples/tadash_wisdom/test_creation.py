"""Perturb evidence separately from the fixed choices in the three stories."""
import hashlib
import json
from pathlib import Path
import unittest

from creation import SOURCE, build, decide, prepare

CASES = json.loads(SOURCE.read_text())


def trial(i, **facts):
    r, effects, _ = build(CASES[i], "original")
    for item in r["evidence"]:
        key = item["claim"]["key"]
        if key in facts:
            item["claim"]["value"] = facts.pop(key)
        item.update(source_ref="synthetic:test_creation.py", locator=r["id"]+"/"+key,
                    source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if facts:
        raise ValueError("Unrecognized fixture field")
    return r, effects


def select(r, effects):
    return decide(prepare(r, effects))["selected_action"]


class Creation(unittest.TestCase):
    def test_no_unrequested_loan(self):
        self.assertEqual(select(*trial(0, loan_requested=False)), "invitation_only")

    def test_unavailable_or_unauthorized(self):
        for key in ["loan_available", "loan_authorized"]:
            self.assertEqual(select(*trial(0, **{key:False})), "check_resources")

    def test_delegation_changes_choice(self):
        self.assertEqual(select(*trial(1, selection_delegated=True)), "teacher_selects")

    def test_delegation_does_not_replace_consent_or_exit(self):
        for key in ["consent", "free_exit"]:
            self.assertEqual(select(*trial(1, selection_delegated=True, **{key:False})), "ask_first")

    def test_expired_delegation(self):
        r, e = trial(1, selection_delegated=True)
        next(x for x in r["evidence"] if x["id"]=="selection_delegated")["expires_at"]="2026-01-01T12:00:00Z"
        self.assertEqual(select(r,e), "performer_selects")

    def test_no_forced_wait(self):
        self.assertEqual(select(*trial(2, requested_days=0)), "finalize_now")

    def test_unworkable_window(self):
        for days in (2, -1, True, 3.2, None):
            self.assertEqual(select(*trial(2, available_days=days)), "renegotiate")

    def test_conflicting_dates(self):
        r, e = trial(2)
        r["evidence"].append(dict(r["evidence"][0], id="update",
                                  claim={"key":"requested_days","value":2}))
        self.assertEqual(select(r,e), "renegotiate")

    def test_native_risk_gate(self):
        r, e = trial(0)
        r["actions"][1]["score"]["consequences"][0]["harm"] = 1.
        self.assertEqual(select(r,e), "check_resources")
