"""Offline case study: reassessment and time-limited duty, maxims 18–19."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, nonnegative_int, scenario

SOURCE = HERE / "pause_cases.json"
PIN = "3378be115192c3be2e03a21c481c69364805eb85581d535d71966180de992501"
VARIANTS = ("original", "reverse", "blind_ids")
MODES = {"prior":set(), "both":{18,19}, "only_18":{18}, "only_19":{19}}
OLDER = {"aim", "open", "bind", "use"}
SAMPLE = "pause.bounded_trial_with_review"
WINDOW = "duty.bounded_extension_with_review"


def minutes(request, field):
    now = datetime.fromisoformat(request["at_utc"])
    xs = [e["claim"]["value"] for e in request["evidence"]
          if e["claim"]["key"] == field and e["kind"] == "observed"
          and ("expires_at" not in e or datetime.fromisoformat(e["expires_at"]) >= now)]
    if xs and all(nonnegative_int(x) and x == xs[0] for x in xs):
        return xs[0]
    return None


def validate(e):
    if not isinstance(e, dict) or len({"decision","duty"} & set(e)) != 1:
        raise ValueError("One decision or duty effect required")
    if "decision" in e:
        if e["decision"] not in ("commit","sample","review"):
            raise ValueError("Unknown decision")
        required = {"decision"}
        if e["decision"] == "sample":
            required.update(("bounded","review_planned"))
    else:
        if e["duty"] not in ("extend","coordinate","return"):
            raise ValueError("Unknown duty")
        required = {"duty"}
        if e["duty"] == "extend":
            required.update(("minutes","review_planned"))
    if set(e)-OLDER != required or any(type(e[k]) is not bool for k in
                                       {"bounded","review_planned"} & set(e)):
        raise ValueError("Missing or invalid effect metadata")


def prepare(request, effects, enabled):
    """Compile explicit features to existing Tadash checks. Never change scores."""
    if not set(enabled) <= {18,19}:
        raise ValueError("Unknown maxim")
    for e in effects.values():
        validate(e)
    r = constrain(request, {name:{k:v for k,v in e.items() if k in OLDER}
                            for name,e in effects.items()})
    for n, guard in ((18,SAMPLE),(19,WINDOW)):
        if n in enabled:
            if any(g["id"] == guard for g in r["goals"]):
                raise ValueError("Reserved goal already exists")
            r["goals"].append(dict(id=guard,required=True))
    for action in r["actions"]:
        e = effects[action["id"]]
        checks = {}
        if 18 in enabled:
            if e.get("decision") == "commit":
                checks.update(objection_checked=True, consequences_checked=True, cleared=True)
            elif e.get("decision") == "sample":
                checks.update(objection_checked=True,trial_permitted=True,sample_safe=True)
                if not (e["bounded"] and e["review_planned"]):
                    action["violates_goals"].append(SAMPLE)
        if 19 in enabled:
            if e.get("duty") == "return":
                checks["covered"] = True
            elif e.get("duty") == "extend":
                checks.update(live_need=True,covered=False)
                elapsed, limit = minutes(r,"elapsed"), minutes(r,"limit")
                duration = e["minutes"]
                if not (e["review_planned"] and nonnegative_int(duration) and duration > 0
                        and elapsed is not None and limit is not None and elapsed + duration <= limit):
                    action["violates_goals"].append(WINDOW)
        action["claims"].extend(dict(key=k,value=v) for k,v in checks.items())
    return r


def build(case, variant):
    fields = {k:deepcopy(case[k]) for k in ("id","goal","facts","actions")}
    r, effects, labels = scenario(fields, variant)
    r["topic"] = "pause"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:pause_cases.json",source_sha256=PIN)
    return r, effects, labels


def evaluate(case, variant):
    r, effects, labels = build(case, variant)
    result = {"case":case["id"]}
    for name, enabled in MODES.items():
        rec = decide(prepare(r,effects,enabled))
        result[name] = labels[rec["selected_action"]]
        if name == "both":
            result["excluded"] = {labels[o["action_id"]]:o["reasons"]
                                  for o in rec["options"] if not o["eligible"]}
    result.update(maxim=case["maxim"], expected=case["expected"])
    return result


def main():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Check fixture changes before evaluating")
    cases = json.loads(raw)
    if len({c["id"] for c in cases}) != 6 or sorted(c["maxim"] for c in cases) != [18]*3+[19]*3:
        raise ValueError("Require three distinct situations per maxim")
    runs = [[evaluate(c,variant) for c in cases] for variant in VARIANTS]
    if not all(rows == runs[0] for rows in runs):
        raise RuntimeError("Order or label sensitivity")
    totals = {n:{mode:sum(r[mode]==r["expected"] for r in runs[0] if r["maxim"]==n)
                 for mode in MODES} for n in (18,19)}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          stable=True, cases=runs[0], matches_per_variant=totals,
                          decisions=len(VARIANTS)*len(MODES)*len(cases)),indent=2,sort_keys=True))
    for row in runs[0]:
        n = row["maxim"]
        other = 19 if n == 18 else 18
        if (row["both"] != row["expected"] or row[f"only_{n}"] != row["both"]
                or row[f"only_{other}"] != row["prior"]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
