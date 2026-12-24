"""Fast checks plus an explicit opt-in replay of the retained experiment."""
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from . import lesson as b
from . import walk as w

PAGES = tuple(map(b.page, b.RINGS))
PLAN = b.score("patterns", PAGES)


class LessonTests(unittest.TestCase):
    def test_orders_against_r04(self):
        names = "Xun Kan Gen Kun Zhen Li Dui Qian Zhen Xun Li Kun Dui Qian Kan Gen"
        self.assertEqual([cue.symbol for _, cue in PLAN], names.split())
        self.assertEqual([cue.number for _, cue in PLAN], list(range(1, 9)) * 2)
        self.assertEqual([cue.bits for _, cue in PLAN[:8]],
                         "011 010 001 000 100 101 110 111".split())
        for ring in b.RINGS:
            self.assertTrue(all(b.accepts(r, ring, b.page(ring)) for r in b.RULES))

    def test_r08_is_a_uniform_offset(self):
        wrong = b.examples("postnatal")[0][1]
        self.assertEqual([(x.number - y.number) % 8 for x, y in zip(wrong, PAGES[1])],
                         [7] * 8)
        self.assertTrue(b.accepts("clockwise", "postnatal", wrong))
        self.assertFalse(b.accepts("origin", "postnatal", wrong))

    def test_transfer(self):
        rules = b.recall()
        self.assertEqual(tuple(rules), b.RULES)
        for ring in b.RINGS:
            outcomes = [[b.accepts(r, ring, row) for _, row in b.examples(ring)]
                        for r in rules]
            self.assertEqual(outcomes, [[True, True, True], [False, True, True],
                                        [False, False, True], [False, False, False]])

    def test_incomplete_duplicate_and_boolean(self):
        row = PAGES[0]
        for bad in (row[:-1], row[:1] + row[:1] + row[2:],
                    row[:1] + (replace(row[1], number=True),) + row[2:]):
            self.assertFalse(b.accepts("patterns", "prenatal", bad))

    def test_provisional_advice_cannot_bypass_reference(self):
        for _, fault in b.examples("prenatal"):
            with self.assertRaises(ValueError):
                b.score("clockwise", [fault, PAGES[1]])

    def test_receipt_must_be_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(ValueError):
                b.recall(root)
            for change in ("drop", "edit", "model", "source"):
                receipt = b.record()
                apps = receipt["applications"]
                if change == "drop":
                    apps.pop()
                elif change == "edit":
                    apps[1]["answer"] = "accept everything"
                elif change == "model":
                    apps[0]["model"] = "invented"
                else:
                    receipt["source_sha256"] = "0" * 64
                b.arcane.atomic_json(root / "practice.json", receipt)
                with self.assertRaises(ValueError):
                    b.recall(root)


class MotionTests(unittest.TestCase):
    def test_contact_boundaries(self):
        before = w.body.PostureState(walk_steps=8)
        for kind in (None, "lower", "protective", "walk"):
            events = [] if kind is None else [{"name": "touchdown", "kind": kind}]
            frame = {"balance": {"model_valid": True}, "posture": {"events_this_frame": events}}
            after = replace(before, walk_steps=8 + (kind == "walk"),
                            protective_steps=int(kind == "protective"))
            seen = w.landing(before, after, frame)
            self.assertEqual(w.cue_at(PLAN, seen, before), PLAN[8] if kind == "walk" else None)
        with self.assertRaises(ValueError):
            w.cue_at(PLAN, "walk", replace(before, walk_steps=16))

    def test_disagreeing_events_and_failure(self):
        before = w.body.PostureState()
        frame = {"balance": {"model_valid": True}, "posture": {"events_this_frame": []}}
        with self.assertRaises(ValueError):
            w.landing(before, replace(before, walk_steps=1), frame)
        with self.assertRaises(RuntimeError):
            w.landing(before, replace(before, phase="failed"), frame)

    def test_restore_refuses_unbound_or_invalid_checkpoint(self):
        cp = {"version": 1, "case": "plain", "lesson": b.KEY,
              "native": w.body.PostureLoop().checkpoint()}
        damaged = deepcopy(cp)
        damaged["native"]["payload"]["posture"]["walk_steps"] = 1
        for bad in (cp, damaged, dict(cp, case="pause"), dict(cp, lesson="other")):
            with self.assertRaises(ValueError):
                w.restore("plain", bad)

    @unittest.skipUnless(os.getenv("BAGUA_REPLAY") == "1", "set BAGUA_REPLAY=1 for V06")
    def test_native_reproduction(self):
        unity = os.getenv("BAGUA_UNITY") == "1"
        actual = w.exercise(unity)
        expected = json.loads((b.HERE / "evidence.json").read_text(encoding="utf-8"))
        for e in expected["episodes"]:
            if not unity:
                e["unity_rows"] = 0
        self.assertEqual(actual, expected)
        for episode, excluded in zip(actual["episodes"], ([], [[462, "lower"]], [[168, "protective"]])):
            self.assertEqual(episode["excluded_contacts"], excluded)
            self.assertEqual(episode["walk_landings"], 16)
            self.assertEqual(episode["restart"]["frames_identical"],
                             episode["ticks"] - episode["restart"]["tick"])
            for counter in ("gas_audit_ticks", "resource_audit_ticks", "physics_valid_ticks"):
                self.assertEqual(episode[counter], episode["ticks"])
            self.assertLessEqual(episode["pressure_peak_kpa"], 300.0001)
            self.assertEqual(episode["unity_rows"], episode["ticks"] * (5 if unity else 0))


if __name__ == "__main__":
    unittest.main()
