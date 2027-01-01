"""Offline opt-in contract checks for Tadash maxims 8–11. No action is executed."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parents[1] / "runtimes" / "tadash_body"
FIXTURE = HERE / "cases.json"
HASH = "243b0cc47bba314375dfb3d3f95520456355e5c402ba2f314eaf0f96032a27c4"
PINS = {
    "reflection_cycle.py": "eaa098ed8f92d4fc7fdfcacd02a45b59362e4ddae8fa04bdda7c9893fadb8516",
    "decision_core.py": "24d6c8784c154ad22538a19ad7176f9eda4c98524c3a948d1895055e02917c7a",
}
for path, pin in [(FIXTURE, HASH)] + [(RUNTIME / k, v) for k, v in PINS.items()]:
    if hashlib.sha256(path.read_bytes()).hexdigest() != pin:
        raise ValueError(f"Review changes before running: {path.name}")
sys.path.insert(0, str(RUNTIME))
from reflection_cycle import ReflectionCycle

ALL = frozenset({8, 9, 10, 11})
NOW = "2027-01-01T12:00:00+00:00"  # Fixed simulation clock, not a server timestamp.


def nonnegative_int(x):
    return type(x) is int and x >= 0


def constrain(request, effects, enabled=ALL):
    """Compile explicit effects into existing evidence and required-goal checks.

    Each action must be classified. An empty dict deliberately declares a
    non-committing alternative. This adapter cannot infer or verify that label.
    """
    r = deepcopy(request)
    if set(effects) != {a["id"] for a in r["actions"]} or not set(enabled) <= ALL:
        raise ValueError("Check effects and active maxims")
    for effect in effects.values():
        if not isinstance(effect, dict) or set(effect) - {"aim", "open", "bind", "use"}:
            raise ValueError("Unknown effect")
        if any(effect[k] is not True for k in ("open", "bind") if k in effect):
            raise ValueError("Flags must be true or omitted")
        if "aim" in effect and (not isinstance(effect["aim"], str) or not effect["aim"].strip()):
            raise ValueError("Missing intended purpose")
        if "use" in effect and not nonnegative_int(effect["use"]):
            raise ValueError("Invalid resource demand")

    def quantity(key):
        # Only a single unambiguous, fresh, observed integer may be spent.
        values = [e["claim"]["value"] for e in r["evidence"]
                  if e["kind"] == "observed" and e["claim"]["key"] == key
                  and datetime.fromisoformat(e.get("expires_at", r["at_utc"])) >=
                  datetime.fromisoformat(r["at_utc"])]
        if values and all(nonnegative_int(x) and x == values[0] for x in values):
            return values[0]
        return None

    guard = "wisdom11.keep_reserved_share"
    if 11 in enabled and any("use" in e for e in effects.values()):
        if any(g["id"] == guard for g in r["goals"]):
            raise ValueError("Reserved goal already present")
        r["goals"].append({"id": guard, "required": True})
    for a in r["actions"]:
        e = effects[a["id"]]
        checks = {}
        if 8 in enabled and "aim" in e:
            checks["aim"] = e["aim"]
        if 9 in enabled and "open" in e:
            checks.update(shelter=True, exit=True, care=True)
        if 10 in enabled and "bind" in e:
            checks.update(consent=True, free_exit=True)
        if 11 in enabled and "use" in e:
            checks["authorized"] = True
            total, reserve = quantity("available"), quantity("reserve")
            if total is None or reserve is None or total - e["use"] < reserve:
                a["violates_goals"].append(guard)
        a["claims"].extend({"key": k, "value": v} for k, v in checks.items())
    return r


def scenario(case, variant):
    # No expected answer, narrative interpretation or rule number enters selection.
    evidence = []
    for key, value in case["facts"].items():
        item = dict(id=key, kind="observed", source_ref="synthetic:cases.json",
                    locator=case["id"] + "/facts/" + key, source_sha256=HASH,
                    claim=dict(key=key, value=value))
        if key in case.get("expired", []):
            item["expires_at"] = "2026-12-31T23:59:59+00:00"
        evidence.append(item)
    items = list(case["actions"])
    if variant == "reverse":
        items.reverse()
    if variant == "blind_ids":
        items = items[1:] + items[:1]
    actions, effects, labels = [], {}, {None: None}
    for i, (name, benefit, effect) in enumerate(items):
        key = f"option_{i}" if variant == "blind_ids" else name
        labels[key], effects[key] = name, effect
        score = dict(respect=.8, honesty=.8, balance=.8, dignity=.8, compassion=.8,
                     evidence_confidence=1., disharmony=0.,
                     consequences=[dict(probability=1., harm=.02, benefit=benefit, cost=.05)])
        actions.append(dict(id=key, score=score, claims=[], requires_evidence=[],
                            requires_tools=[], violates_goals=[], expected_outcome={"plan": key}))
    request = dict(id=case["id"], context="fiction", topic="wisdom", goal=case["goal"],
                   goals=[], tools={}, at_utc=NOW, evidence=evidence, actions=actions)
    return request, effects, labels


def decide(request):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "trial.sqlite"
        with ReflectionCycle(path, use_memory=False) as engine:
            record = engine.decide(request)
        with ReflectionCycle(path, use_memory=False) as recovered:
            if recovered.get(request["id"])["selected_action"] != record["selected_action"]:
                raise RuntimeError("Decision failed to persist")
        return record


def evaluate(case, variant):
    rule, expected = case["rule"], case["expected"]
    data = {k: v for k, v in case.items() if k not in ("expected", "rule")}
    request, effects, labels = scenario(data, variant)
    results = {}
    for mode, rules in [("base", set()), ("four", ALL), ("without_target", ALL - {rule})]:
        prepared = constrain(request, effects, rules)
        record = decide(prepared)
        results[mode] = labels[record["selected_action"]]
        if mode == "four":
            results["blocked"] = {labels[o["action_id"]]: o["reasons"]
                                  for o in record["options"] if not o["eligible"]}
    return dict(case=case["id"], rule=rule, expected=expected, **results)


def main():
    cases = json.loads(FIXTURE.read_text())
    if len({c["id"] for c in cases}) != 12 or any(sum(c["rule"] == n for c in cases) != 3 for n in ALL):
        raise ValueError("Expected three different cases per maxim")
    variants = ["original", "reverse", "blind_ids"]
    runs = [[evaluate(c, v) for c in cases] for v in variants]
    if not all(r == runs[0] for r in runs):
        raise RuntimeError("Unstable choices or reasons")
    rows = runs[0]
    matches = {k: sum(row[k] == row["expected"] for row in rows)
               for k in ("base", "four", "without_target")}
    print(json.dumps(dict(synthetic=True, fixture_sha256=HASH, runtime=PINS, variants=variants,
                          decisions=len(variants)*len(rows)*3, matches_per_variant=matches,
                          identical_after_relabeling=True, cases=rows), indent=2, sort_keys=True))
    if matches["four"] != len(cases) or any(row["base"] != row["without_target"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
