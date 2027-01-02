"""Counterexamples and reproducibility checks for the ninth book."""
from copy import deepcopy
import json
import unittest

from becoming import HERE, RULES, build, decide, evaluate, load_cases, prepare, report


class Practice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {case["id"]: case for case in load_cases()}

    def choose(self, name, **facts):
        case = deepcopy(self.cases[name])
        case["facts"].update(facts)
        return evaluate(case, "blind_ids")["with_rules"]

    def test_receipt(self):
        result = report()
        self.assertEqual(result, json.loads((HERE / "becoming_results.json").read_text()))
        self.assertEqual(result["decisions"], 216)
        for row in result["cases"]:
            self.assertEqual(row["expected"], row["with_rules"])
            self.assertEqual(row["base"], row["without_target"])

    def test_no_answer_leakage(self):
        for case in self.cases.values():
            fields = {k: case[k] for k in ("id", "goal", "facts", "actions")}
            self.assertEqual(build(case, "original"), build(fields, "original"))

    def test_memory(self):
        self.assertEqual(self.choose("key", current=True), "key_a")
        self.assertIsNone(self.choose("solo", ready=False))

    def test_essential_work(self):
        self.assertEqual(self.choose("loom", essential=True, optional=False), "loom_a")

    def test_both_deadlines(self):
        self.assertEqual(self.choose("press", later=3), "press_a")
        self.assertEqual(self.choose("choir", now=9), "choir_a")
        for value in (None, -1, True, 1.5, "12"):
            self.assertEqual(self.choose("well", upkeep=value), "well_b")
        with self.assertRaises(ValueError):
            self.choose("press", afford_later=True)

    def test_handover(self):
        self.assertEqual(self.choose("watch", duty=False, safe=True), "watch_a")

    def test_habit(self):
        self.assertEqual(self.choose("rhythm", alternative=False), "rhythm_b")

    def test_gift(self):
        self.assertEqual(self.choose("letter", wants=True, direct_need=False), "letter_a")

    def test_absence(self):
        self.assertEqual(self.choose("tuning", record=True), "tuning_a")
        self.assertEqual(self.choose("letters", scope=False, reversible=True), "letters_b")

    def test_original_and_rights(self):
        self.assertEqual(self.choose("tape", preserved=True), "tape_a")
        self.assertEqual(self.choose("tape", preserved=True, rights=False), "tape_b")
        self.assertEqual(self.choose("words", benefit=True), "words_a")

    def test_contradiction_and_expiry(self):
        for expire in (False, True):
            req, effects, _ = build(self.cases["garden"], "original")
            item = next(e for e in req["evidence"] if e["claim"]["key"] == "scope")
            if expire:
                item["expires_at"] = "2026-12-01T00:00:00+00:00"
            else:
                other = deepcopy(item)
                other["id"] = "counter"
                other["claim"]["value"] = False
                req["evidence"].append(other)
            self.assertEqual(decide(prepare(req, effects, RULES))["selected_action"], "garden_b")

    def test_old_guards(self):
        req, effects, _ = build(self.cases["garden"], "original")
        effects["garden_a"]["bind"] = True
        self.assertEqual(decide(prepare(req, effects, RULES))["selected_action"], "garden_b")
        effects["garden_a"]["move"] = "unknown"
        with self.assertRaises(ValueError):
            prepare(req, effects, RULES)


if __name__ == "__main__":
    unittest.main()
