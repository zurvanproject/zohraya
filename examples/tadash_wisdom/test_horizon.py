"""Counterexamples for the declared evidence contracts of maxim 14."""
import hashlib
import json
from pathlib import Path
import unittest

from horizon import SOURCE, build, decide, prepare

CASES = json.loads(SOURCE.read_text())


def trial(i):
    r, a, _ = build(CASES[i], "original")
    return r, CASES[i]["question"], a


def choose(r, q, a):
    for row in r["evidence"]:
        row.update(source_ref="synthetic:test_horizon.py", locator=r["id"]+"/"+row["id"],
                   source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    return decide(prepare(r, q, a, "horizon"))["selected_action"]


class Horizon(unittest.TestCase):
    def test_expired_tracks(self):
        r, q, a = trial(1)
        r["evidence"][0]["expires_at"] = "2026-01-01T00:00:00Z"
        self.assertEqual(choose(r,q,a), "unknown_visitor")

    def test_contradicted_tracks(self):
        r, q, a = trial(1)
        r["evidence"].append(dict(r["evidence"][0], id="other",
                                   claim={"key":"compatible_tracks","value":False}))
        self.assertEqual(choose(r,q,a), "unknown_visitor")

    def test_direct_contradiction_prevents_conjecture(self):
        r, q, a = trial(1)
        r["evidence"].append(dict(r["evidence"][0], id="direct",claim={"key":q,"value":False}))
        self.assertEqual(choose(r,q,a), "unknown_visitor")

    def test_absence_of_observation_cannot_prove_absence(self):
        r, q, a = trial(2)
        r["evidence"].clear()
        self.assertEqual(choose(r,q,a), "uncertain")

    def test_fog_lifts(self):
        r, q, a = trial(0)
        r["evidence"] = [dict(r["evidence"][0], id="survey", claim={"key":q,"value":True})]
        self.assertEqual(choose(r,q,a), "island_is_there")

    def test_uncorroborated_inference(self):
        r, q, a = trial(1)
        r["evidence"][0]["kind"] = "inference"
        self.assertEqual(choose(r,q,a), "unknown_visitor")

    def test_circular_or_empty_clues_rejected(self):
        r, q, a = trial(1)
        for basis in ({}, {q:True}):
            a["possibly_fox"]["basis"] = basis
            with self.assertRaises(ValueError):
                choose(r,q,a)

    def test_risk_veto_not_overridden(self):
        r, q, a = trial(2)
        r["actions"][2]["score"]["consequences"][0]["harm"] = 1.0
        self.assertEqual(choose(r,q,a), "uncertain")
