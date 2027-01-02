"""Offline practice for book IX. Synthetic decisions only. Run from this directory."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, scenario

SOURCE = HERE / "becoming_cases.json"
PIN = "0a0bf979bec41062983c1bb82a0c01ae5c5c8a4a6be09792fb2c2311ce835bd8"
VARIANTS = ("original", "reverse", "blind_ids")
# Each move needs all its listed facts. Empty tuples are bounded alternatives.
RULES = {
    21: {"assign": ("current", "ready"), "restrict": ("current_objection",), "wait": ()},
    22: {"invite": ("optional", "willing"), "finish": ("essential",)},
    23: {"own": ("afford_now", "afford_later"), "limit": ()},
    24: {"notice": ("free", "safe"), "routine": ("duty",)},
    25: {"habit": ("usual",), "change": ("alternative",)},
    26: {"teach": ("wants", "means", "time"), "give": ("direct_need",)},
    27: {"act": ("scope", "reversible", "record"), "defer": ()},
    28: {"create": ("rights", "benefit", "preserved"), "store": (),
         "duplicate": ("duplicate_needed",)},
}
GATES = {move: (rule, keys) for rule, moves in RULES.items() for move, keys in moves.items()}


def load_cases():
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != PIN:
        raise ValueError("Review updated cases")
    cases = json.loads(data)
    if (Counter(c["rule"] for c in cases) != Counter({n: 3 for n in RULES})
            or len({c["id"] for c in cases}) != 24 or len({c["goal"] for c in cases}) != 24):
        raise ValueError("Three distinct cases per maxim required")
    for c in cases:
        for _, _, effect in c["actions"]:
            if effect["move"] not in RULES[c["rule"]]:
                raise ValueError("Check move classification")
    return cases


def build(case, variant):
    fields = {k: case[k] for k in ("id", "goal", "actions")}
    facts = fields["facts"] = dict(case["facts"])
    for name, budget, cost in (("afford_now", "now", "entry"),
                               ("afford_later", "later", "upkeep")):
        if name in facts:
            raise ValueError("Budget flags must be derived")
        pair = (facts.get(budget), facts.get(cost))
        if all(type(x) is int and x >= 0 for x in pair):
            facts[name] = pair[0] >= pair[1]
    req, effects, labels = scenario(fields, variant)
    for row in req["evidence"]:
        row.update(source_ref="synthetic:" + SOURCE.name, source_sha256=PIN)
    return req, effects, labels


def prepare(request, effects, enabled):
    prior = {k: {field: val for field, val in e.items() if field != "move"}
             for k, e in effects.items()}
    result = constrain(request, prior)
    for action in result["actions"]:
        move = effects[action["id"]].get("move")
        if move not in GATES:
            raise ValueError("Unknown move")
        rule, keys = GATES[move]
        if rule in enabled:
            action["claims"].extend({"key": key, "value": True} for key in keys)
    return result


def evaluate(case, variant):
    request, effects, labels = build(case, variant)
    row = {"case": case["id"], "rule": case["rule"], "expected": case["expected"]}
    modes = {"base": set(), "with_rules": set(RULES),
             "without_target": set(RULES) - {case["rule"]}}
    for name, enabled in modes.items():
        rec = decide(prepare(request, effects, enabled))
        row[name] = labels[rec["selected_action"]]
        if name == "with_rules":
            row["excluded"] = {labels[o["action_id"]]: o["reasons"]
                               for o in rec["options"] if not o["eligible"]}
    return row


def report():
    cases = load_cases()
    runs = [[evaluate(c, v) for c in cases] for v in VARIANTS]
    if any(run != runs[0] for run in runs):
        raise RuntimeError("Order or label sensitivity")
    rows = runs[0]
    totals = {m: sum(r[m] == r["expected"] for r in rows)
              for m in ("base", "with_rules", "without_target")}
    return dict(synthetic=True, fixture_sha256=PIN, engine=PINS, variants=list(VARIANTS),
                decisions=len(rows)*len(VARIANTS)*3, stable=True,
                matches_per_variant=totals, cases=rows)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
