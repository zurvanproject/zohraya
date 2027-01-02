"""Maxim 14. Compare typed claims using the native Tadash evidence and risk gates."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, decide, scenario

SOURCE = HERE / "horizon_cases.json"
PIN = "2ed223b275713e7167731259450509a54e1d2a42534d2bd6e25ece0497de7404"
VARIANTS = ("original", "reverse", "blind_ids")
MODES = ("scores", "facts", "horizon")


def prepare(request, question, answers, mode):
    """Only boolean propositions with one explicitly scoped question per request.

    A hypothesis lists necessary observed clues, not proof of its conclusion.
    The fixture designer supplies this relevance judgment. Original rules remain.
    """
    r = deepcopy(request)
    if mode not in MODES or not isinstance(question, str) or not question.strip():
        raise ValueError("Invalid mode or question")
    if set(answers) != {a["id"] for a in r["actions"]}:
        raise ValueError("Every option needs a declared answer type")
    guard = "horizon.no_contradicted_guess"
    if any(g["id"] == guard for g in r["goals"]):
        raise ValueError("Reserved goal already present")
    if mode == "horizon":
        r["goals"].append(dict(id=guard, required=True))
    now = datetime.fromisoformat(r["at_utc"])
    direct = [e["claim"]["value"] for e in r["evidence"]
              if e["kind"] == "observed" and e["claim"]["key"] == question
              and ("expires_at" not in e or datetime.fromisoformat(e["expires_at"]) >= now)]
    for action in r["actions"]:
        spec = answers[action["id"]]
        if spec == {"answer":"unknown"}:
            continue
        if type(spec.get("value")) is not bool:
            raise ValueError("Boolean proposition required")
        if spec.get("answer") == "fact" and set(spec) == {"answer", "value"}:
            if mode != "scores":
                action["claims"].append(dict(key=question, value=spec["value"]))
            continue
        if spec.get("answer") != "possible" or set(spec) != {"answer","value","basis"}:
            raise ValueError("Invalid answer declaration")
        clues = spec["basis"]
        if (not isinstance(clues, dict) or not clues or question in clues or
                any(not k.strip() or type(v) is not bool for k, v in clues.items())):
            raise ValueError("Declare non-circular boolean clues")
        if mode == "horizon":
            action["claims"].extend(dict(key=k, value=v) for k,v in clues.items())
            if any(value is not spec["value"] for value in direct):
                action["violates_goals"].append(guard)
    return r


def build(case, variant):
    data = {k: deepcopy(case[k]) for k in ("id", "goal", "facts", "actions")}
    r, answers, names = scenario(data, variant)
    r["topic"] = "horizon"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:horizon_cases.json", source_sha256=PIN)
        if row["id"] in case.get("authored", []):
            row["kind"] = "authored"
    return r, answers, names


def evaluate(case, variant):
    r, answers, names = build(case, variant)
    out = {"case":case["id"]}
    for mode in MODES:
        decision = decide(prepare(r, case["question"], answers, mode))
        out[mode] = names[decision["selected_action"]]
        if mode == "horizon":
            out["excluded"] = {names[o["action_id"]]:o["reasons"]
                               for o in decision["options"] if not o["eligible"]}
    out["expected"] = case["expected"]
    return out


def main():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Check fixture changes before evaluating")
    cases = json.loads(raw)
    if len(cases) != 3 or len({c["id"] for c in cases}) != 3:
        raise ValueError("Three distinct situations required")
    trials = [[evaluate(c, v) for c in cases] for v in VARIANTS]
    if not all(rows == trials[0] for rows in trials):
        raise RuntimeError("Order or label sensitivity")
    totals = {m: sum(r[m] == r["expected"] for r in trials[0]) for m in MODES}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          stable=True, cases=trials[0], matches_per_variant=totals,
                          decisions=len(VARIANTS)*len(MODES)*len(cases)), indent=2, sort_keys=True))
    if totals["horizon"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
