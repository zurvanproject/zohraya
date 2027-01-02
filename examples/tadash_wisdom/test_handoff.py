"""Boundary checks for maxim 29, separate from the three primary situations."""
from copy import deepcopy
import json
import unittest

from handoff import HERE, build, cases, decide, evaluate, prepare, report


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.music, self.ledger, self.voices = cases()

    def choose(self, case, **facts):
        sample = deepcopy(case)
        sample["facts"].update(facts)
        return evaluate(sample, "blind_ids")["with_29"]

    def test_receipt(self):
        actual = report()
        self.assertEqual(actual, json.loads((HERE / "handoff_results.json").read_text()))
        self.assertEqual(actual["matches_per_variant"], {"base": 1, "with_29": 3})
        self.assertEqual(actual["decisions"], 18)

    def test_target_is_not_an_input(self):
        c = dict(self.music, expected="play_written")
        self.assertEqual(self.choose(c), "improvise")

    def test_no_invitation_without_support(self):
        for key in ("creative_scope", "resources", "fallback_ready"):
            with self.subTest(key=key):
                self.assertEqual(self.choose(self.music, **{key: False}), "play_written")

    def test_consent_and_exit_apply_in_both_modes(self):
        for key in ("free_exit", "consent"):
            self.voices["facts"][key] = False
            row = evaluate(self.voices, "reverse")
            for mode in ("base", "with_29"):
                self.assertEqual(row[mode], "keep_entire_project")
            self.voices["facts"][key] = True

    def test_authorized_transfer(self):
        self.assertEqual(self.choose(self.ledger, transfer_allowed=True), "pass_signoff")
        self.assertEqual(self.choose(self.ledger, transfer_allowed=True, accepted=False),
                         "reconcile_and_sign")

    def test_missing_permission(self):
        del self.voices["facts"]["transfer_allowed"]
        self.assertEqual(self.choose(self.voices), "share_editing")

    def test_expired_or_conflicting_permission(self):
        self.ledger["facts"]["transfer_allowed"] = True
        for expired in (True, False):
            req, effects, _ = build(self.ledger, "original")
            entry = next(r for r in req["evidence"] if r["claim"]["key"] == "transfer_allowed")
            if expired:
                entry["expires_at"] = "2026-12-01T00:00:00+00:00"
            else:
                other = deepcopy(entry)
                other["id"] = "dispute"
                other["claim"]["value"] = False
                req["evidence"].append(other)
            self.assertEqual(decide(prepare(req, effects, True))["selected_action"],
                             "reconcile_and_sign")

    def test_unclassified_action(self):
        req, effects, _ = build(self.music, "original")
        effects["improvise"]["move"] = "other"
        with self.assertRaises(ValueError):
            prepare(req, effects, True)


if __name__ == "__main__":
    unittest.main()
