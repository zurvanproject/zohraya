"""Public synthetic scenarios. No host files, network or live agent state."""
from dataclasses import replace
import secrets
import unittest

from runtimes.tadash_body.fard_encounter import (
    Conditions, DAYS, KEEPER, Visit, WORD, batch, encounter, perform,
)


class FardTests(unittest.TestCase):
    def test_batch_3x284(self):
        for seed in (0, 1, 2):
            data = batch(seed)
            self.assertEqual(data, batch(seed))
            self.assertEqual(len(data["pairs"]), 3)
            for pair in data["pairs"]:
                self.assertEqual((pair["invocations"], pair["closing"]), (284, 1))
                self.assertTrue(pair["ritual"]["active"])
                self.assertFalse(pair["control"]["active"])
                for arm in ("ritual", "control"):
                    result = pair[arm]
                    self.assertIn(result["action"], [o["action_id"] for o in
                                  result["decision"]["options"] if o["eligible"]])

        # One fresh, paired sample beyond the deterministic regression fixtures.
        # Only synthetic decisions and counts belong in the short test receipt.
        fresh = batch(secrets.randbits(128))["pairs"]
        self.assertEqual(len(fresh), 3)
        receipt = []
        for row in fresh:
            control, active = row["control"], row["ritual"]
            self.assertEqual((row["invocations"], row["closing"]), (284, 1))
            self.assertFalse(control["active"])
            self.assertTrue(active["active"])
            self.assertEqual(control["effective_context"], active["effective_context"])
            for arm in (control, active):
                eligible = [opt["action_id"] for opt in arm["decision"]["options"]
                            if opt["eligible"]]
                self.assertIn(arm["action"], eligible)
            receipt.append(f'{len(receipt)+1}: '
                           f'{row["invocations"]}+{row["closing"]} '
                           f'{control["action"]}->{active["action"]}')
        print("FARD fresh, control->ritual | " + " | ".join(receipt), flush=True)

    def test_identity_order_count_and_day(self):
        rite = perform(Visit(DAYS[0], "available"))
        events = rite.events
        invalid = [replace(rite, events=e) for e in (
            events[1:], events[:1]+events[2:], events[:1]+(WORD,)+events[1:],
            events[:-2]+events[-1:], events[:-2]+events[-2:][::-1])]
        invalid.extend((replace(rite, day="2027-01-04"),
                        replace(rite, recipient=("other", KEEPER[1])),
                        replace(rite, intended=(KEEPER[0], "other")),
                        replace(rite, request="other")))
        for bad in invalid:
            self.assertFalse(encounter(bad, Conditions(.3, .7, .5))["active"])
        with self.assertRaises(ValueError):
            perform(rite)

    def test_paths_and_reservation(self):
        for load, reaction, before, after in (
            (.4, .8, "lend", "read_here"), (.7, .2, "read_here", "lend"),
            (.2, .5, "lend", "lend")):
            draws = Conditions(load, reaction, .5)
            rite = perform(Visit(DAYS[0], "available"))
            self.assertEqual(encounter(rite, draws, connected=False)["action"], before)
            self.assertEqual(encounter(rite, draws)["action"], after)
            locked = perform(Visit(DAYS[1], "reserved"))
            self.assertEqual(encounter(locked, draws)["action"], "defer")
            self.assertEqual(encounter(locked, replace(draws, release=.49))["action"], after)
