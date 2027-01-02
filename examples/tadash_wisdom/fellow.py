"""Offline case study of maxim 20. Only hypothetical decisions are recorded."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, scenario

SOURCE = HERE / "fellow_cases.json"
PIN = "659520984e1a6c0ef7a25b0c62919a9d23c28c68f31e6acb33ce139ef95565ca"
VARIANTS = ("original", "reverse", "blind_ids")
OLDER = {"aim", "open", "bind", "use"}
# Conditions of each declared move, independent of case IDs, payoffs and expected choices.
REQUIRE = {
    "prepare": dict(need_now=False, likely_need=True, practice_available=True, practice_allowed=True),
    "defer": dict(need_now=False),
    "help": dict(need_now=True, competent=True, permitted=True, available=True, safe=True),
    "handover": dict(need_now=True, specialist_ready=True, handover_allowed=True, accepted=True),
    "coordinate": {},  # Ask for information. Does not assert or transfer responsibility.
}


def prepare(request, effects, enabled):
    """Use native fresh evidence checks without changing scores or overriding risk."""
    for e in effects.values():
        if not isinstance(e, dict) or set(e)-OLDER != {"move"} or e["move"] not in REQUIRE:
            raise ValueError("Classify each action with a known move")
    r = constrain(request, {name:{k:v for k,v in e.items() if k in OLDER}
                            for name,e in effects.items()})
    if enabled:
        for a in r["actions"]:
            move = effects[a["id"]]["move"]
            a["claims"].extend({"key":k, "value":v} for k,v in REQUIRE[move].items())
    return r


def build(case, variant):
    fields = {k:deepcopy(case[k]) for k in ("id","goal","facts","actions")}
    r, effects, labels = scenario(fields, variant)
    r["topic"] = "fellow_travellers"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:fellow_cases.json",source_sha256=PIN)
    return r, effects, labels


def evaluate(case, variant):
    r, effects, labels = build(case, variant)
    result = {"case":case["id"]}
    for key, enabled in (("prior",False), ("with_20",True)):
        rec = decide(prepare(r,effects,enabled))
        result[key] = labels[rec["selected_action"]]
        if enabled:
            result["excluded"] = {labels[o["action_id"]]:o["reasons"]
                                  for o in rec["options"] if not o["eligible"]}
    result["expected"] = case["expected"]
    return result


def main():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Review updated cases")
    cases = json.loads(raw)
    if len(cases) != 3 or len({c["id"] for c in cases}) != 3:
        raise ValueError("Three distinct situations required")
    runs = [[evaluate(c,variant) for c in cases] for variant in VARIANTS]
    if not all(rows == runs[0] for rows in runs):
        raise RuntimeError("Order or label sensitivity")
    totals = {m:sum(r[m]==r["expected"] for r in runs[0]) for m in ("prior","with_20")}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          stable=True, cases=runs[0], matches_per_variant=totals,
                          decisions=len(VARIANTS)*2*len(cases)),indent=2,sort_keys=True))
    if totals["with_20"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
