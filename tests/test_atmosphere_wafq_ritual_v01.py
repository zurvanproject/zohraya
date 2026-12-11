import unittest
from tools import atmosphere_wafq_ritual_v01 as w


class WafqRitualTests(unittest.TestCase):
    def test_seed_and_exact_matrix(self):
        self.assertEqual(list(map(w.abjad, w.WORDS)), [7,140,292,505])
        self.assertEqual(w.candidate(1), [[7,140,292,505],[291,506,6,141],[507,294,138,5],[139,4,508,293]])

    def test_source_arithmetic_reconstruction(self):
        for seed, expected in (
            ((8,11,14,1), [[8,11,14,1],[13,2,7,12],[3,16,9,6],[10,5,4,15]]),
            ((181,211,83,325), [[181,211,83,325],[82,326,180,212],[327,85,209,179],[210,178,328,84]]),
            ((317,84,129,66), [[317,84,129,66],[128,67,316,85],[68,131,82,315],[83,314,69,130]]),
        ):
            self.assertEqual(w.square(*seed), expected)
            self.assertEqual(w.line_sums(expected), [sum(seed)]*10)

    def test_three_rounds_and_faults(self):
        out = w.rehearse(w.EXPECTED_PHASES, w.EXPECTED_ROUNDS)
        self.assertEqual(len(out["steps"]), 9)
        self.assertEqual(out["passed"], 12)
        self.assertTrue(out["all_passed"])
        self.assertTrue(all(x["runtime_authority"] == "none" and not x["physical_execution"] for x in out["steps"]))
        self.assertFalse(out["real_host_execution"])

    def test_same_sum_is_not_enough(self):
        m = [list(reversed(r)) for r in w.candidate(1)]
        self.assertEqual(w.line_sums(m), [944]*10)
        self.assertEqual(w.verdict(m, 1), "HOLD")
        self.assertEqual(w.verdict(w.candidate(1), True), "HOLD")

    def test_contract_mismatch(self):
        with self.assertRaises(ValueError):
            w.rehearse(("shen","qi","jing"), w.EXPECTED_ROUNDS)

    def test_actual_atmosphere_contract(self):
        out = w.atmosphere_rehearse()
        self.assertTrue(out["all_passed"])
        self.assertEqual(out["passed"], 12)


if __name__ == "__main__":
    unittest.main()
