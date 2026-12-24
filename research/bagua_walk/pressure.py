"""Offline V06 contact comparison. No changes to the native body or its checkpoints."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
import json
from math import ceil, isclose, isfinite
from pathlib import Path

from . import walk

MODES = {"native": (.12, 300.), "short": (.09, 300.), "reserve": (.12, 270.)}
DT = .05
REFERENCE = Path(__file__).with_name("evidence.json")


def configure(loop, mode):
    """Use a smaller feasible region *before* solving for contact forces.

    V06 uses the same contact solver for planning, reflexes and load allocation.
    Only this experimental instance receives a conservative planning copy.
    """
    if mode not in MODES or loop.design["pressure_ceiling_kpa"] != 300.:
        raise ValueError("unrecognized experiment or fixture")
    goal = MODES[mode][1]
    if not 0 < goal <= loop.design["pressure_ceiling_kpa"]:
        raise ValueError("invalid planning limit")
    if mode == "reserve":
        plan = deepcopy(loop.design)
        plan["pressure_ceiling_kpa"] = goal
        loop.contact = walk.body.ContactModel(plan)
    return loop


def request(loop, case, mode):
    tick = round(loop.state.time_s / DT) + 1
    env = walk.environment(case, tick, loop.state.walk_steps == 16)
    return replace(env, step_length_m=MODES[mode][0])


def restore(snapshot, case, mode):
    if snapshot["experiment"] != [1, case, mode, *MODES[mode]]:
        raise ValueError("mismatched experiment")
    loop = walk.body.PostureLoop.restore(snapshot["native"])
    if (round(loop.state.time_s / DT), loop.state.phase) != walk.CUTS[case]:
        raise ValueError("mismatched checkpoint phase")
    return configure(loop, mode)


def measure(contact, areas, goal):
    """Reconstruct pressures from force and original area, without clipping."""
    fields = contact["normal_N"], contact["pressure_kpa"]
    ids = [p["id"] for p in contact["patches"]]
    if not ids or len(ids) != len(set(ids)) or any(set(f) != set(ids) for f in fields):
        raise ValueError("contact patches and forces disagree")
    measured = {}
    for patch in contact["patches"]:
        key, local = patch["id"], patch["local_id"]
        area = areas[local]
        if (patch["area_m2"] != area or area <= 0 or patch["side"] not in ("L", "R")
                or key != patch["side"] + "_" + local):
            raise ValueError("patch identity or geometry changed")
        p = contact["normal_N"][key] / area / 1000.
        if (not isfinite(p) or p < -1e-7 or p > goal + 1e-7
                or not isclose(p, contact["pressure_kpa"][key], rel_tol=0, abs_tol=1e-7)):
            raise ValueError("inconsistent or excessive pressure")
        measured[key] = p
    return measured


def run(case, mode):
    if not __debug__:
        raise RuntimeError("native audits require assertions")
    loop = configure(walk.body.PostureLoop(), mode)
    fixture = deepcopy(loop.design)
    areas = {p["id"]: p["area_m2"] for p in fixture["patches"]}
    step, goal = MODES[mode]
    resources = walk.audits.ConservationAudit(asdict(loop.body.state))
    gases, physics = walk.audits.GasAudit(loop), walk.audits.PhysicsAudit(loop)
    peaks, steps, excluded = [], [], []
    at_ceiling, near = Counter(), Counter()
    replay, identical = None, 0
    tail_peak = 0.
    cut = walk.CUTS[case][0]
    for tick in range(1, walk.LIMIT + 1):
        before = deepcopy(loop.state)
        env = request(loop, case, mode)
        frame = loop.step(env)
        kind = walk.landing(before, loop.state, frame)
        if kind == "walk":
            steps.append(tick)
        elif kind:
            excluded.append([tick, kind])
        resources.frame(frame)
        gases.frame(frame)
        physics.frame(frame, env)
        values = measure(frame["contact"], areas, goal)
        peaks.append(max(values.values()))
        at_ceiling.update(k for k, v in values.items() if v >= 300. - 1e-6)
        near.update(k for k, v in values.items() if v >= 285. - 1e-6)
        tail_peak = max(tail_peak, walk.body.norm(frame["posture"]["tail_torque_actual_Nm"]))
        if mode == "reserve" and tick == cut:
            record = {"experiment": [1, case, mode, step, goal], "native": loop.checkpoint()}
            replay = restore(json.loads(json.dumps(record, allow_nan=False)), case, mode)
        elif replay is not None:
            if replay.step(request(replay, case, mode)) != frame:
                raise RuntimeError(f"replay diverged at {tick}")
            identical += 1
        if loop.state.walk_steps == 16 and loop.state.phase == "double_support":
            break
    else:
        raise RuntimeError("incomplete walk")
    if mode == "reserve" and (not identical or replay.checkpoint() != loop.checkpoint()):
        raise RuntimeError("incomplete restart")
    counts = [physics.result()["valid_frames"], gases.result()["frames"], resources.result()["frames"]]
    if counts != [tick] * 3 or fixture != loop.design or len(steps) != 16:
        raise RuntimeError("invalid coverage, design or step count")
    return {
        "case": case, "mode": mode, "step_cm": round(step * 100), "planning_kpa": goal,
        "ticks": tick, "walk_ticks": steps, "excluded": excluded,
        "end": loop.state.phase, "com_y_m": round(loop.state.com_m[1], 6),
        "peak_kpa": round(max(peaks), 6), "p95_kpa": round(sorted(peaks)[ceil(.95*tick)-1], 6),
        "mean_peak_kpa": round(sum(peaks)/tick, 6),
        "ticks_at_300": sum(p >= 300. - 1e-6 for p in peaks),
        "ticks_at_or_above_285": sum(p >= 285. - 1e-6 for p in peaks),
        "patch_ticks_at_300": dict(sorted(at_ceiling.items())),
        "patch_ticks_at_or_above_285": dict(sorted(near.items())),
        "peak_tail_torque_Nm": round(tail_peak, 6),
        "audited_ticks": dict(zip(("physics", "gas", "resources"), counts)),
        "replay": {"cut": cut, "equal_frames": identical, "equal_end": True} if replay else None,
    }


def exercise():
    baseline = {e["case"]: e for e in json.loads(REFERENCE.read_text())["episodes"]}
    rows = []
    for case in walk.CUTS:
        ref = baseline[case]
        for mode in MODES:
            row = run(case, mode)
            if mode != "short" and (row["ticks"] != ref["ticks"]
                    or row["walk_ticks"] != [l["tick"] for l in ref["landings"]]
                    or row["excluded"] != ref["excluded_contacts"]):
                raise RuntimeError("12 cm landing schedule changed")
            if mode == "native" and row["peak_kpa"] != ref["pressure_peak_kpa"]:
                raise RuntimeError("baseline changed")
            rows.append(row)
    return {"fixture": "Tadash V06", "hard_limit_kpa": 300, "tick_seconds": DT, "episodes": rows}


if __name__ == "__main__":
    print(json.dumps(exercise(), indent=2, allow_nan=False))
