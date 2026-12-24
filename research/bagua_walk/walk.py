"""Link the existing V06 walk to a two-ring recall exercise in simulation only."""
import argparse
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

from . import lesson

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/body_v06"
# The retained V06 code imports some siblings by bare name. Limit the path change.
with patch.object(sys, "path", [str(NATIVE), *sys.path]):
    from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08.body_v06 import (
        posture_step as body, run_balance_checks as audits,
    )

# 1-based completed ticks. Restore during a swing, a cancellation and a recovery.
CUTS = {"plain": (1076, "walk_swing"), "pause": (454, "lower"),
        "slip": (163, "protective_swing")}
LIMIT = 2600


def environment(case, tick, complete):
    if case not in CUTS:
        raise ValueError("unknown exercise")
    if case == "slip" and tick <= 240:
        # The existing checks use the same file via a bare module import.
        return body.GaitEnvironment(**vars(audits.environment("slip_recovery", tick - 1)))
    pause = case == "pause" and 451 <= tick <= 490
    return body.GaitEnvironment(command="stand" if pause or complete else "walk")


def landing(before, after, frame):
    """Double-check the counter transition against the native event, not the command."""
    if not frame["balance"]["model_valid"] or after.phase == "failed":
        raise RuntimeError(after.failed_reason or "invalid support")
    delta = (after.walk_steps - before.walk_steps,
             after.protective_steps - before.protective_steps)
    events = [e for e in frame["posture"]["events_this_frame"] if e["name"] == "touchdown"]
    kind = events[0]["kind"] if events else None
    expected = {None: (0, 0), "lower": (0, 0), "walk": (1, 0), "protective": (0, 1)}
    if len(events) > 1 or expected.get(kind) != delta:
        raise ValueError("contact and counters disagree")
    return kind


def cue_at(plan, kind, before):
    if kind != "walk":
        return None
    if type(before.walk_steps) is not int or not 0 <= before.walk_steps < len(plan):
        raise ValueError("unexpected extra walk contact")
    return plan[before.walk_steps]


def restore(case, snapshot):
    """The native walk counter is the only cue cursor. Never restore a second index."""
    if (snapshot["case"] != case or snapshot["lesson"] != lesson.KEY
            or snapshot["version"] != 1):
        raise ValueError("wrong checkpoint binding")
    loop = body.PostureLoop.restore(snapshot["native"])
    tick = round(loop.state.time_s / .05)
    if ((tick, loop.state.phase) != CUTS[case] or type(loop.state.walk_steps) is not int
            or not 0 <= loop.state.walk_steps < 16):
        raise ValueError("wrong resume point")
    return loop


def project(case, tick, env, before, after, kind):
    """Optional read-only cross-check with the real Unity V1 adapter from PR 320."""
    from research.unity_core_v1.body import observe_handoff
    rows = observe_handoff(env, env, before, after, episode="bagua-" + case, tick=tick)
    bits = {r.stream: r.binary_value for r in rows}
    if (len(rows) != 5 or bits != {"goal": int(env.command == "walk"),
                                   "selection": int(env.command == "walk"),
                                   "walk": int(kind == "walk"),
                                   "protective": int(kind == "protective"), "terminal": 0}
            or any(type(r).read(r.wire()) != r for r in rows)):
        raise ValueError("Unity projection mismatch")
    return len(rows)


def run(case, plan, *, unity=False):
    if not __debug__:
        raise RuntimeError("native audits require assertions enabled")
    if plan != lesson.score("patterns", [lesson.page(r) for r in lesson.RINGS]):
        raise ValueError("plan must match this lesson")
    cut, phase = CUTS[case]
    loop = body.PostureLoop()
    resources = audits.ConservationAudit(asdict(loop.body.state))
    gases, physics = audits.GasAudit(loop), audits.PhysicsAudit(loop)
    steps, excluded = [], []
    replay = None
    peak = observations = compared = 0
    trace = hashlib.sha256()
    for tick in range(1, LIMIT + 1):
        before = deepcopy(loop.state)
        env = environment(case, tick, len(steps) == len(plan))
        frame = loop.step(env)
        kind = landing(before, loop.state, frame)
        resources.frame(frame)
        gases.frame(frame)
        physics.frame(frame, env)
        if unity:
            observations += project(case, tick, env, before, loop.state, kind)
        peak = max(peak, max(frame["contact"]["pressure_kpa"].values()))
        current = cue_at(plan, kind, before)
        if current is not None:
            ring, cue = current
            steps.append({"tick": tick, "ring": ring, **asdict(cue)})
        elif kind:
            excluded.append([tick, kind])
        if len(steps) != loop.state.walk_steps:
            raise RuntimeError("cue drift")
        if tick == cut:
            snapshot = {"version": 1, "case": case, "lesson": lesson.KEY,
                        "native": loop.checkpoint()}
            replay = restore(case, json.loads(json.dumps(snapshot, allow_nan=False)))
            cursor = replay.state.walk_steps
        elif replay is not None:
            # Reconstruct the command from the restored state, not the first run's log.
            next_tick = round(replay.state.time_s / .05) + 1
            env2 = environment(case, next_tick, replay.state.walk_steps == len(plan))
            prior = deepcopy(replay.state)
            replay_frame = replay.step(env2)
            observed = landing(prior, replay.state, replay_frame)
            if (next_tick != tick or replay_frame != frame
                    or cue_at(plan, observed, prior) != current):
                raise RuntimeError(f"replay diverged at {tick}")
            compared += 1
        trace.update(json.dumps([tick, loop.state.phase, kind, loop.state.walk_steps]).encode())
        if len(steps) == len(plan) and loop.state.phase == "double_support":
            break
    else:
        raise RuntimeError("did not finish in double support")
    if not compared or loop.checkpoint() != replay.checkpoint():
        raise RuntimeError("missing or divergent final checkpoint")
    return {"case": case, "ticks": tick, "walk_landings": len(steps),
            "excluded_contacts": excluded, "end_phase": loop.state.phase,
            "restart": {"tick": cut, "phase": phase, "cues_before": cursor,
                        "frames_identical": compared, "same_final_checkpoint": True},
            "pressure_peak_kpa": round(peak, 4), "unity_rows": observations,
            "physics_valid_ticks": physics.result()["valid_frames"],
            "gas_audit_ticks": gases.result()["frames"],
            "resource_audit_ticks": resources.result()["frames"],
            "events_sha256": trace.hexdigest(), "landings": steps}


def exercise(unity=False):
    choices = lesson.recall()
    pages = [lesson.page(r) for r in lesson.RINGS]
    plan = lesson.score(choices[-1], pages)
    probes = lesson.examples("prenatal")
    results = [{"rule": rule, "false_accepts": [fault for fault, row in probes
                if lesson.accepts(rule, "prenatal", row)]} for rule in choices]
    return {"scope": "offline_reference_assisted", "lesson_sha256": lesson.KEY,
            "prenatal_transfer": results,
            "episodes": [run(case, plan, unity=unity) for case in CUTS]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unity", action="store_true", help="requires the PR 320 overlay")
    print(json.dumps(exercise(parser.parse_args().unity), indent=2, allow_nan=False))
