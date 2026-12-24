from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import response_probe as r
from . import memory_probe as m


class ResponseTests(unittest.TestCase):
    def test_decision_link_continuity_and_silence(self):
        results = r.exercise()
        self.assertEqual(len(results), 3)
        for case, row in zip(m.CASES, results, strict=True):
            self.assertEqual(row["case"], case)
            self.assertTrue(row["replay_equal"] and row["unchanged_identity_and_ledger"])
            self.assertEqual([x["response"] for x in row["sequence"]],
                             ["own_mistake", "verify", "celebrate"])
            self.assertEqual([x["without_affect"] for x in row["sequence"]],
                             ["continue_task", "verify", "continue_task"])
            self.assertIn(r.FAULTS[case], row["sequence"][0]["text"])
            self.assertIn(r.FAULTS[case], row["sequence"][2]["text"])
            for held in row["quiet"]:
                self.assertIsNone(held["text"])
                self.assertEqual(held["response"], "respect_space")
                self.assertEqual(held["pressure"], 0)
                self.assertFalse(held["retaliation"])

    def test_only_verified_repair_counts(self):
        for case in m.CASES:
            with TemporaryDirectory() as temp, m.ReflectionCycle(Path(temp) / "case.db") as db:
                first, missing, corrected = r.history(db, case)
                record = db.get(corrected)
                self.assertEqual(r.signals(db, db.get(missing)), {"uncertainty": 1.})
                self.assertEqual(r.signals(db, record), {"repair": 1., "success": 1.})
                unlinked = dict(record, recalled_feedback_ids=[])
                self.assertEqual(r.signals(db, unlinked), {})
                for field in ("unverified", "changed"):
                    bad = deepcopy(record)
                    if field == "unverified":
                        bad["feedback"]["verified"] = False
                    else:
                        bad["actual_outcome"]["accepted"] = True
                    self.assertEqual(r.signals(db, bad), {"uncertainty": 1.})
                clean = m.assess(db, case, "clean", m.lesson.page("prenatal"))
                self.assertEqual(r.signals(db, clean), {})

    def test_duplicate_and_ambiguous_boundary_cannot_advance_state(self):
        for case in m.CASES:
            with TemporaryDirectory() as temp, m.ReflectionCycle(Path(temp) / "case.db") as db:
                first, _, _ = r.history(db, case)
                state = r.affect.initial_state()
                r.respond(db, state, first)
                after = deepcopy(state)
                for flag in (None, 0, False):
                    with self.assertRaises(ValueError):
                        r.respond(db, state, first, space_requested=flag)
                    self.assertEqual(after, state)
