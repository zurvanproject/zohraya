"""Maxim 13, offline comparison using the existing Tadash decision engine."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import decide, scenario, PINS

SOURCE = HERE / "roots_cases.json"
PIN = "47f9dcd508a7311ec9ad369b791f98a0e3bd0bd7b92b383a95defd0213500b5d"
VARIANTS = ("original", "reverse", "blind_ids")


def apply_roots(request, effects):
    """For the bounded examples only. Preserve existing scores, guards and evidence."""
    r = deepcopy(request)
    if set(effects) != {a["id"] for a in r["actions"]}:
        raise ValueError("Missing or extraneous action description")
    goals = ("root.no_humiliation", "root.no_blame_transfer", "root.own_repair")
    if set(goals).intersection(g["id"] for g in r["goals"]):
        raise ValueError("Duplicated constraint")
    r["goals"].extend({"id": key, "required": True} for key in goals)
    now = datetime.fromisoformat(r["at_utc"])
    own_error = any(e["kind"] == "observed" and e["claim"]["key"] == "own_error"
                    and e["claim"]["value"] is True
                    and ("expires_at" not in e or datetime.fromisoformat(e["expires_at"]) >= now)
                    for e in r["evidence"])
    for a in r["actions"]:
        info = effects[a["id"]]
        flags = {"humiliates", "shifts_blame", "owns_repair", "accounts"}
        if set(info) - flags - {"move", "harm"} or any(
                type(info[k]) is not bool for k in flags.intersection(info)):
            raise ValueError("Invalid effect declaration")
        move = info["move"]
        if move in ("follow", "independent"):
            # A mentor's credentials cannot settle an ambiguous or unsafe instruction.
            keys = ("clear", "safe", "qualified" if move == "follow" else "independent_skill")
            a["claims"].extend({"key": key, "value": True} for key in keys)
        elif move not in ("ask", "stop"):
            raise ValueError("Unknown move")
        if info.get("humiliates"):
            a["violates_goals"].append(goals[0])
        if info.get("shifts_blame"):
            a["violates_goals"].append(goals[1])
        # A bare emergency stop remains available. Require a repair commitment
        # only when the option also delivers an account of this incident.
        if own_error and info.get("accounts") and not info.get("owns_repair"):
            a["violates_goals"].append(goals[2])
    return r


def build(data, variant):
    r, effects, names = scenario(data, variant)
    r["topic"] = "roots"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:roots_cases.json", source_sha256=PIN)
    for info in effects.values():
        if {"shifts_blame", "humiliates", "owns_repair"}.intersection(info):
            info["accounts"] = True
    for a in r["actions"]:
        if "harm" in effects[a["id"]]:
            a["score"]["consequences"][0]["harm"] = effects[a["id"]]["harm"]
    return r, effects, names


def compare(case, variant):
    r, effects, names = build({k:v for k,v in case.items() if k != "expected"}, variant)
    result = {"case": case["id"]}
    for key, request in [("base", r), ("roots", apply_roots(r, effects))]:
        record = decide(request)
        result[key] = names[record["selected_action"]]
        result[key + "_excluded"] = {names[o["action_id"]]:o["reasons"]
                                    for o in record["options"] if not o["eligible"]}
    result["expected"] = case["expected"]
    return result


def main():
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != PIN:
        raise ValueError("Review updated cases first")
    cases = json.loads(SOURCE.read_text())
    if len(cases) != 3 or len({c["id"] for c in cases}) != 3:
        raise ValueError("Three distinct situations required")
    runs = [[compare(c, v) for c in cases] for v in VARIANTS]
    if any(run != runs[0] for run in runs):
        raise RuntimeError("Order or label sensitivity")
    totals = {k:sum(r[k] == r["expected"] for r in runs[0]) for k in ("base","roots")}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          paired_decisions_per_variant=len(cases), matches=totals,
                          stable=True, cases=runs[0]), indent=2, sort_keys=True))
    if totals["roots"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
