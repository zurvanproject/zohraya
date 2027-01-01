"""Offline, synthetic comparisons of maxims 16 and 17. Decisions only."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experiment import PINS, constrain, decide, scenario

SOURCE = HERE / "stewardship_cases.json"
PIN = "e17ca651607584a273ff58852d80fdf04a2c2af5b7458c5ab4640b8c2736cb2d"
VARIANTS = ("original", "reverse", "blind_ids")
MODES = {"prior":set(), "both":{16,17}, "only_16":{16}, "only_17":{17}}
OLDER = {"aim", "open", "bind", "use"}
GOALS = {16:("life.no_quota",), 17:("power.no_coercion", "power.narrow",
                                   "power.temporary", "power.independent_review")}


def validate_effect(e):
    if not isinstance(e, dict) or not {"activity","response"}.intersection(e):
        raise ValueError("Classify each action")
    allowed = set(OLDER)
    if "activity" in e:
        allowed.update(("activity", "quota"))
        if e["activity"] not in ("play","quiet","work","check"):
            raise ValueError("Unknown activity")
    if "response" in e:
        allowed.add("response")
        if e["response"] not in ("restrict_person","talk","exit","check","limit_flow","alert"):
            raise ValueError("Unknown intervention")
        if e["response"] == "talk" and e.get("bind") is not True:
            raise ValueError("Keep the existing consent check for joint participation")
        if e["response"] == "limit_flow":
            required = {"targeted","temporary","review"}
            if not required <= set(e):
                raise ValueError("Missing intervention limits")
            allowed.update(required)
    if set(e) - allowed or any(type(e[k]) is not bool for k in
                               {"quota","targeted","temporary","review"}.intersection(e)):
        raise ValueError("Invalid effect fields")


def prepare(request, effects, enabled):
    """Reuse the constraints from 8–11 in all four conditions, with unchanged scores."""
    if not set(enabled) <= {16,17}:
        raise ValueError("Unknown maxim")
    for e in effects.values():
        validate_effect(e)
    r = constrain(request, {name:{k:v for k,v in e.items() if k in OLDER}
                            for name,e in effects.items()})
    guards = [name for n in sorted(enabled) for name in GOALS[n]]
    if any(g["id"] in guards for g in r["goals"]):
        raise ValueError("Reserved goal already exists")
    r["goals"].extend(dict(id=g,required=True) for g in guards)
    for action in r["actions"]:
        e = effects[action["id"]]
        conflicts = action["violates_goals"]
        claims = {}
        if 16 in enabled and "activity" in e:
            if e.get("quota"):
                conflicts.append(GOALS[16][0])
            if e["activity"] != "check":
                claims["preference"] = e["activity"]
                if e["activity"] in ("quiet","play"):
                    # These stories concern a scheduled role with a possible handover.
                    claims["covered"] = True
        if 17 in enabled and "response" in e:
            move = e["response"]
            if move == "restrict_person":
                conflicts.append(GOALS[17][0])
            elif move == "talk":
                claims.update(wishes_to_talk=True, ongoing_harm=False)
            elif move == "exit":
                # Departure is unconditional. Any risk at the sluice is assessed separately.
                pass
            elif move == "limit_flow":
                claims.update(authorized=True, ongoing_harm=True, review_available=True)
                for flag, goal in zip(("targeted","temporary","review"), GOALS[17][1:]):
                    if not e[flag]:
                        conflicts.append(goal)
        action["claims"].extend(dict(key=k,value=v) for k,v in claims.items())
    return r


def build(case, variant):
    data = {k:deepcopy(case[k]) for k in ("id","goal","facts","actions")}
    r, effects, names = scenario(data,variant)
    r["topic"] = "stewardship"
    for row in r["evidence"]:
        row.update(source_ref="synthetic:stewardship_cases.json",source_sha256=PIN)
    return r, effects, names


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
        raise ValueError("Review updated cases")
    cases = json.loads(raw)
    if len({c["id"] for c in cases}) != 6 or sorted(c["maxim"] for c in cases) != [16]*3+[17]*3:
        raise ValueError("Require three distinct situations per maxim")
    runs = [[evaluate(c,variant) for c in cases] for variant in VARIANTS]
    if not all(rows == runs[0] for rows in runs):
        raise RuntimeError("Order or label sensitivity")
    totals = {n:{mode:sum(r[mode]==r["expected"] for r in runs[0] if r["maxim"]==n)
                 for mode in MODES} for n in (16,17)}
    print(json.dumps(dict(synthetic=True, fixture=PIN, engine=PINS, variants=VARIANTS,
                          stable=True, cases=runs[0], matches_per_variant=totals,
                          decisions=len(VARIANTS)*len(MODES)*len(cases)),indent=2,sort_keys=True))
    for row in runs[0]:
        n = row["maxim"]
        other = 17 if n == 16 else 16
        if (row["both"] != row["expected"] or row[f"only_{n}"] != row["both"]
                or row[f"only_{other}"] != row["prior"]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
