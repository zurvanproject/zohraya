"""Regression checks for the three V06 gait conditions."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from . import pressure as p


EVIDENCE = Path(__file__).with_name("pressure_evidence.json")


class PressureTests(unittest.TestCase):
    def setUp(self):
        self.body = p.walk.body.PostureLoop()
        self.areas = {q["id"]: q["area_m2"] for q in self.body.design["patches"]}
        self.contact = self.body.contact.solve(self.body.state.feet_m, ["L"],
                                               [.196, 0.], self.body.weight)

    def test_planner_changes_only_its_copy(self):
        before = deepcopy(self.body.design)
        p.configure(self.body, "reserve")
        self.assertEqual(self.body.design, before)
        self.assertEqual(self.body.contact.design, dict(before, pressure_ceiling_kpa=270.))
        self.assertEqual(self.body.checkpoint()["payload"]["design"], before)
        self.assertEqual(p.walk.body.PostureLoop().contact.design, before)

    def test_force_over_area_matches_report(self):
        measured = p.measure(self.contact, self.areas, 300.)
        self.assertEqual(set(measured), {"L_ball", "L_toe_1", "L_toe_2", "L_toe_3"})
        self.assertAlmostEqual(sum(v * 1000 * self.areas[k[2:]] for k, v in measured.items()),
                               self.body.weight)

    def test_reject_clipped_reading_and_patch_substitution(self):
        for fault in ("clipped", "size", "missing", "duplicate", "nan", "too_high"):
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                c = deepcopy(self.contact)
                if fault == "size":
                    c["patches"][1]["area_m2"] *= 1.1
                elif fault == "missing":
                    del c["normal_N"]["L_toe_3"]
                elif fault == "duplicate":
                    c["patches"].append(c["patches"][0])
                elif fault == "nan":
                    c["normal_N"]["L_toe_3"] = float("nan")
                else:
                    c["normal_N"]["L_toe_3"] = 299000. * self.areas["toe_3"]
                    c["pressure_kpa"]["L_toe_3"] = 270. if fault == "clipped" else 299.
                p.measure(c, self.areas, 270.)

    def test_reject_any_inconsistent_readout_below_goal(self):
        for toe in (1, 2, 3):
            c = deepcopy(self.contact)
            c["pressure_kpa"][f"L_toe_{toe}"] -= 1.
            with self.assertRaises(ValueError):
                p.measure(c, self.areas, 270.)

    def test_restore_refuses_swapped_case_limit_or_early_tick(self):
        for case in p.walk.CUTS:
            for tag in ([1, "other", "reserve", .12, 270.],
                        [1, case, "reserve", .12, 300.], [1, case, "reserve", .12, 270.]):
                with self.assertRaises(ValueError):
                    p.restore({"experiment": tag, "native": self.body.checkpoint()}, case, "reserve")

    def test_stored_comparisons(self):
        data = json.loads(EVIDENCE.read_text())
        self.assertEqual(len(data["episodes"]), 9)
        for case in p.walk.CUTS:
            rows = {e["mode"]: e for e in data["episodes"] if e["case"] == case}
            a, b, c = (rows[m] for m in ("native", "short", "reserve"))
            self.assertEqual([a["peak_kpa"], b["peak_kpa"], c["peak_kpa"]], [300., 300., 270.])
            self.assertLess(b["com_y_m"], a["com_y_m"])
            self.assertEqual(c["ticks_at_or_above_285"], 0)
            self.assertGreater(a["ticks_at_300"], 0)
            self.assertLess(c["mean_peak_kpa"], a["mean_peak_kpa"])
            self.assertGreater(c["peak_tail_torque_Nm"], a["peak_tail_torque_Nm"])
            for key in ("ticks", "walk_ticks", "excluded"):
                self.assertEqual(c[key], a[key])
            for row in rows.values():
                self.assertEqual(len(row["walk_ticks"]), 16)
                self.assertEqual(row["end"], "double_support")
                self.assertEqual(set(row["audited_ticks"].values()), {row["ticks"]})
                self.assertLessEqual(row["peak_tail_torque_Nm"], 60.)
            self.assertTrue(c["replay"]["equal_end"])
            self.assertEqual(c["replay"]["cut"] + c["replay"]["equal_frames"], c["ticks"])

    @unittest.skipUnless(os.getenv("PRESSURE_REPLAY") == "1", "set PRESSURE_REPLAY=1 for V06")
    def test_reproduce_all_nine(self):
        self.assertEqual(p.exercise(), json.loads(EVIDENCE.read_text()))


if __name__ == "__main__":
    unittest.main()
