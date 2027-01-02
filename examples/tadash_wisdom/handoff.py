"""Three fictional exercises in handing over work (Tadash maxim 29)."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, scenario

SOURCE = HERE / "handoff_cases.json"
PIN = "60a83d0521aa57c075775ca3de4012b31e6811dfef78575a6276579bfc130fd0"
VARIANTS = ("original", "reverse", "blind_ids")
# Each story has one collaborator. Consent and free exit apply in both arms.
REQUIRES = {
    "invite": ("creative_scope", "resources", "fallback_ready"),
    "transfer": ("transfer_allowed", "resources", "accepted"),
    "retain": (),
    "pause": (),
}


def cases():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Check scenario changes")
    items = json.loads(raw)
    if len(items) != 3 or any(len({c[k] for c in items}) != 3 for k in ("id", "goal")):
        raise ValueError("Expected three different situations")
    return items


def build(case, variant):
    fields = {k: deepcopy(case[k]) for k in ("id", "goal", "facts", "actions")}
    req, effects, labels = scenario(fields, variant)
    for row in req["evidence"]:
        row.update(source_ref="synthetic:" + SOURCE.name, source_sha256=PIN)
    return req, effects, labels


def prepare(req, effects, enabled):
    prior = {}
    for key, effect in effects.items():
        move = effect.get("move")
        if move not in REQUIRES:
            raise ValueError("Unclassified handoff")
        prior[key] = {k: v for k, v in effect.items() if k != "move"}
        if move in ("invite", "transfer"):
            prior[key]["bind"] = True
    result = constrain(req, prior)
    if enabled:
        for action in result["actions"]:
            move = effects[action["id"]]["move"]
            action["claims"].extend({"key": k, "value": True} for k in REQUIRES[move])
    return result


def evaluate(case, variant):
    req, effects, labels = build(case, variant)
    row = {"case": case["id"]}
    for name, enabled in (("base", False), ("with_29", True)):
        record = decide(prepare(req, effects, enabled))
        row[name] = labels[record["selected_action"]]
        row[name + "_excluded"] = {labels[o["action_id"]]: o["reasons"]
                                   for o in record["options"] if not o["eligible"]}
    row["expected"] = case["expected"]
    return row


def report():
    items = cases()
    runs = [[evaluate(c, v) for c in items] for v in VARIANTS]
    if any(run != runs[0] for run in runs):
        raise RuntimeError("Order or relabeling changed a decision or rejection")
    matches = {m: sum(r[m] == r["expected"] for r in runs[0]) for m in ("base", "with_29")}
    return dict(synthetic=True, engine=PINS, fixture_sha256=PIN, cases=runs[0],
                variants=list(VARIANTS), decisions=2*len(items)*len(VARIANTS),
                stable=True, matches_per_variant=matches)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
