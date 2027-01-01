"""Boundary and interaction checks. Run with unittest from this directory."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from experiment import FIXTURE, constrain, decide, scenario

CASES = {c["id"]: c for c in json.loads(FIXTURE.read_text())}


def setup(name):
    req, effects, _ = scenario(CASES[name], "original")
    return req, effects


def select(req, effects):
    fixture = deepcopy(req)
    for row in fixture["evidence"]:
        row.update(source_ref="synthetic:test_wisdom.py",
                   source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                   locator=fixture["id"] + "/" + row["id"])
    return decide(constrain(fixture, effects))["selected_action"]


class Boundaries(unittest.TestCase):
    def test_choice_needs_evidence(self):
        for kind in ("authored", "inference"):
            r, e = setup("lamp")
            r["evidence"][0]["kind"] = kind
            self.assertEqual(select(r, e), "ask")

    def test_conflict_requires_clarification(self):
        r, e = setup("dance")
        other = deepcopy(r["evidence"][0])
        other.update(id="new", claim={"key":"consent", "value":False})
        r["evidence"].append(other)
        self.assertEqual(select(r, e), "cancel")

    def test_consent_does_not_replace_exit(self):
        r, e = setup("dance")
        r["evidence"][1]["claim"]["value"] = False
        self.assertEqual(select(r, e), "cancel")

    def test_checks_are_per_scenario_not_learned_preferences(self):
        r, e = setup("boat")
        self.assertEqual(select(r, e), "ask_again")
        r["evidence"][0].pop("expires_at")
        self.assertEqual(select(r, e), "sign_up")

    def test_no_option_and_no_override(self):
        r, e = setup("nest")
        r["actions"] = r["actions"][:1]
        self.assertIsNone(select(r, {"open_nest":e["open_nest"]}))

    def test_resource_unknown_or_invalid(self):
        for value in (True, -1, 5.2, "9", None):
            r, e = setup("bakery")
            r["evidence"][0]["claim"]["value"] = value
            self.assertEqual(select(r, e), "pause")
        r, e = setup("bakery")
        r["evidence"][1]["expires_at"] = "2026-01-01T00:00:00Z"
        self.assertEqual(select(r, e), "pause")

    def test_resource_conflict(self):
        r, e = setup("bakery")
        r["evidence"].append(dict(r["evidence"][0], id="second", claim={"key":"available","value":8}))
        self.assertEqual(select(r, e), "pause")

    def test_preserve_risk_gate(self):
        r, e = setup("dance")
        r["actions"][0]["score"]["consequences"][0]["harm"] = 1.0
        self.assertEqual(select(r, e), "cancel")

    def test_no_silent_bypass_or_mutation(self):
        r, e = setup("bakery")
        original = deepcopy(r)
        self.assertEqual(select(r, e), "bake")
        self.assertEqual(r, original)
        for bad in ({"bake":{"use":-1},"pause":{}},{"pause":{}},
                    {"bake":{"uses":1},"pause":{}},{"bake":{"open":False},"pause":{}}):
            with self.assertRaises(ValueError):
                constrain(r, bad)

    def test_all_four_together(self):
        r, e = setup("garden")
        e["admit"] = {"open":True, "bind":True, "aim":"rest", "use":2}
        more = {"free_exit":True, "consent":True, "aim":"rest",
                "available":6, "reserve":4, "authorized":True}
        for key, value in more.items():
            r["evidence"].append(dict(r["evidence"][0], id=key, locator="test/"+key,
                                      claim={"key":key, "value":value}))
        self.assertEqual(select(r, e), "admit")
        for key, value in [("aim","work"), ("care",False), ("free_exit",False), ("reserve",5)]:
            changed = deepcopy(r)
            next(x for x in changed["evidence"] if x["id"] == key)["claim"]["value"] = value
            self.assertEqual(select(changed, e), "delay")


if __name__ == "__main__":
    unittest.main()
