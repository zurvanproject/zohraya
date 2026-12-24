from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import memory_probe as m


class MemoryTests(unittest.TestCase):
    def test_backup_cold_process_and_missing_reference(self):
        results = m.exercise()
        self.assertEqual(len(results["trials"]), 3)
        for case, row in zip(m.CASES, results["trials"], strict=True):
            on, off = row["on"], row["off"]
            self.assertEqual(on["same_request"], off["same_request"])
            self.assertEqual(on["recalled"], [case + "-teach"])
            self.assertFalse(off["recalled"])
            self.assertEqual(on["check"], "patterns")
            self.assertTrue(on["correct"])
            self.assertFalse(off["correct"])
            for arm in (on, off):
                self.assertTrue(arm["accepted_clean"])
                self.assertTrue(arm["no_reference_abstains"])
        diagnosis = results["quick_check_diagnostic"]
        self.assertEqual(diagnosis["uniform_prior"]["brier"], .25)
        self.assertAlmostEqual(diagnosis["one_negative_laplace"]["brier"], 5 / 18, places=6)

    def test_scope_and_unverified_feedback(self):
        for case in m.CASES:
            with TemporaryDirectory() as temp, m.ReflectionCycle(Path(temp) / "trial.db") as db:
                m.teach(db, case, verified=False)
                first = db.decide(m.request(case, "unverified", m.transfer(case)))
                self.assertEqual(first["recalled_feedback_ids"], [])
                seen = m.request(case, "verified", m.transfer(case))
                db.decide(seen)
                db.complete(seen["id"], {"matches": False}, verified=True,
                            evidence=[m.witness()], reason="scope fixture")
                task = m.request(case, "different", m.transfer(case))
                task["context"] += ":different-edition"
                self.assertEqual(db.decide(task)["recalled_feedback_ids"], [])
                self.assertEqual(db.decide(m.request(case, "same", m.transfer(case)))
                                 ["recalled_feedback_ids"], [seen["id"]])

    def test_ledger_replay_and_conflicting_evidence(self):
        for case in m.CASES:
            with TemporaryDirectory() as temp, m.ReflectionCycle(Path(temp) / "trial.db") as db:
                self.assertEqual(m.teach(db, case), m.teach(db, case))
                self.assertEqual(len(db.export()["decisions"]), 1)
                task = m.request(case, "conflict", m.transfer(case))
                task["evidence"].append(dict(m.witness(), id="second",
                                              claim={"key": "reference", "value": "different"}))
                decision = db.decide(task)
                self.assertIsNone(decision["selected_action"])
                self.assertIn("claim:reference", decision["unknown"])
