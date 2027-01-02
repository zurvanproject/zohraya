"""Offline case study of maxim 15. No external actions or stored user history."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, nonnegative_int, scenario

SOURCE = HERE / "creation_cases.json"
PIN = "b95ebe57d606177a1b9baf5b576395e407d4ccbfbcb30e567e9f1be6aac3bb8a"
VARIANTS = ("original", "reverse", "blind_ids")
PARTS = frozenset(("access", "selector", "review_days"))
OLDER = {"aim", "open", "bind", "use"}


def days(request, key):
    now = datetime.fromisoformat(request["at_utc"])
    values = [e["claim"]["value"] for e in request["evidence"]
              if e["kind"] == "observed" and e["claim"]["key"] == key
              and ("expires_at" not in e or datetime.fromisoformat(e["expires_at"]) >= now)]
    if values and all(nonnegative_int(x) and x == values[0] for x in values):
        return values[0]
    return None


def prepare(request, effects, enabled=PARTS):
    """Retain maxims 8–11 in every comparison. The caller labels action effects."""
    if not set(enabled) <= PARTS:
        raise ValueError("Unknown aspect")
    for e in effects.values():
        if not isinstance(e, dict) or set(e) - OLDER - PARTS or not PARTS.intersection(e):
            raise ValueError("Describe each new action explicitly")
        if "access" in e and e["access"] not in ("invite","offer","check"):
            raise ValueError("Invalid access action")
        if "selector" in e and e["selector"] not in ("teacher","performer","ask"):
            raise ValueError("Invalid selector")
        if "review_days" in e and e["review_days"] is not None and not nonnegative_int(e["review_days"]):
            raise ValueError("Invalid review interval")
    r = constrain(request, {name:{k:v for k,v in e.items() if k in OLDER}
                            for name,e in effects.items()})
    guard = "creation.requested_window"
    if "review_days" in enabled and any("review_days" in e for e in effects.values()):
        if any(g["id"] == guard for g in r["goals"]):
            raise ValueError("Reserved goal already exists")
        r["goals"].append(dict(id=guard, required=True))
    for action in r["actions"]:
        e = effects[action["id"]]
        checks = {}
        if "access" in enabled:
            if e.get("access") == "invite":
                checks["loan_requested"] = False
            if e.get("access") == "offer":
                checks.update(loan_requested=True, loan_available=True, loan_authorized=True)
        if "selector" in enabled and e.get("selector") == "teacher":
            checks["selection_delegated"] = True
        if "review_days" in enabled and e.get("review_days") is not None:
            wanted, limit = days(r, "requested_days"), days(r, "available_days")
            if wanted is None or limit is None or not wanted <= e["review_days"] <= limit:
                action["violates_goals"].append(guard)
        action["claims"].extend(dict(key=k,value=v) for k,v in checks.items())
    return r


def build(case, variant):
    fields = {k:deepcopy(case[k]) for k in ("id","goal","facts","actions")}
    r, effects, labels = scenario(fields, variant)
    r["topic"] = "creation"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:creation_cases.json",source_sha256=PIN)
    return r, effects, labels


def evaluate(case, variant):
    request, effects, labels = build(case, variant)
    result = {"case":case["id"]}
    modes = {"earlier":set(), "with_15":PARTS}
    modes.update({"without_"+part:PARTS-{part} for part in sorted(PARTS)})
    for name, enabled in modes.items():
        record = decide(prepare(request, effects, enabled))
        result[name] = labels[record["selected_action"]]
        if name == "with_15":
            result["excluded"] = {labels[o["action_id"]]:o["reasons"]
                                  for o in record["options"] if not o["eligible"]}
    result["expected"] = case["expected"]
    return result


def main():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Review updated cases")
    cases = json.loads(raw)
    if len(cases) != 3 or len({c["id"] for c in cases}) != 3:
        raise ValueError("Three distinct situations required")
    trials = [[evaluate(c, v) for c in cases] for v in VARIANTS]
    if not all(rows == trials[0] for rows in trials):
        raise RuntimeError("Order or label sensitivity")
    modes = ["earlier","with_15"] + ["without_"+part for part in sorted(PARTS)]
    totals = {m:sum(r[m]==r["expected"] for r in trials[0]) for m in modes}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          stable=True, cases=trials[0], matches_per_variant=totals,
                          decisions=len(VARIANTS)*len(modes)*len(cases)),indent=2,sort_keys=True))
    if totals["with_15"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
