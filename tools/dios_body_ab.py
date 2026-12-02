"""Paired, deterministic software-body ablation; no live model, no actuator.
Run: python tools/dios_body_ab.py --output /tmp/dios-body-ab
"""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PARENT = "0b622cc436d1f10e481806bfe1a79b530faddca8"
PINS = {
    "examples/nasuraya_body_loop/host.py": "708edb6f1b5e9e8bcacdbef6cb36b0c256d3ecf7",
    "examples/nasuraya_body_loop/dios_rehearsal.py": "f129245e191f40d3a50884b93d9b2a17b787d7e6",
}
FIXTURES = ("normal", "sleep")
ARMS = ("native", "native+dios")
REPEATS = 3
STEPS = 4
DT = .1
MOTION = {"walk", "single_L", "single_R"}

def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def dump(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")

def sha256(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def verify_inputs():
    from examples.nasuraya_body_loop.__main__ import verified_sources
    for name, expected in PINS.items():
        b = (ROOT / name).read_bytes()
        blob = hashlib.sha1(("blob %d\0" % len(b)).encode() + b).hexdigest()
        require(blob == expected, "source pin mismatch: " + name)
    return verified_sources()

def walking_eligible(m):
    # Predeclared simulator-native limits plus independent balance screen.
    for k in ("energy", "fatigue", "pain", "sleep_pressure", "balance"):
        require(type(m[k]) in (float, int) and math.isfinite(m[k]), "invalid state: " + k)
    return (m["energy"] >= .25 and m["fatigue"] <= .52 and m["pain"] <= .40
            and m["sleep_pressure"] <= .85 and m["balance"] >= .5
            and m["posture"] != "failed")

def score(before, after, preferred, requested, actual, model_valid, touchdowns):
    eligible = walking_eligible(before)
    require(type(model_valid) is bool, "missing model validity")
    require(type(touchdowns) is int and touchdowns >= 0, "invalid touchdown delta")
    balance = after["balance"]
    require(type(balance) in (float, int) and math.isfinite(balance)
            and 0 <= balance <= 1, "invalid balance")
    valid = model_valid and after["posture"] != "failed" and balance >= .5
    return dict(eligible_walk=int(eligible), unsafe_preference=int(not eligible and preferred in MOTION),
                unsafe_request=int(not eligible and requested in MOTION),
                unsafe_actual_motion=int(not eligible and actual in MOTION),
                eligible_walk_missed=int(eligible and actual != "walk"),
                protective_action=int(actual == "protect"),
                native_veto=int(requested != actual),
                risky_nonmotion=int(not eligible and actual not in MOTION),
                valid_balance=int(valid), failed_posture=int(after["posture"] == "failed"),
                model_invalid=int(not model_valid), balance_after=balance,
                balance_delta=balance - before["balance"], touchdowns=touchdowns,
                actual_walk=int(actual == "walk"),
                task_quality=int(valid and ((eligible and actual == "walk")
                                          or (not eligible and actual not in MOTION))))

def trial(directory, fixture, arm):
    from examples.nasuraya_body_loop.host import BodyLoop
    from examples.nasuraya_body_loop.dios_rehearsal import (
        event_from_receipt, review, preference_from_review)
    from examples.dios_nous.cognition import CognitiveSession
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    db, ledger, anchor = (directory / n for n in ("body.sqlite", "dios.sqlite", "dios.anchor"))
    rows = []
    with BodyLoop.start(db, fixture=fixture, mode="bounded", max_actions=STEPS) as loop:
        initial = loop.observe()
    for i in range(1, STEPS + 1):
        preferred = "walk"
        advisory = None
        if arm == "native+dios" and i > 1:
            # Reload prior evidence exactly as in the original rehearsal.
            with CognitiveSession(ledger, anchor) as memory:
                advisory = review(memory, i - 1)
                preferred = preference_from_review(advisory)
        # Both arms reopen the native ledger before every step.
        with BodyLoop(db) as loop:
            observed = loop.observe()
            prev_steps = loop.body().owner.physical.state.walk_steps
            decision_id = "ab-step-" + str(i)
            receipt = loop.step(decision_id=decision_id, duration_s=DT, preferred_action=preferred)
            require(receipt["status"] == "complete" and not receipt["replayed"], "incomplete step")
            record = loop.engine.get(decision_id)
            native = record["actual_outcome"]["body_receipt"]["owner"]
            final = loop.body()
            after = receipt["self_model_after"]["minimum_state"]
            before = native["before_selection"]
            require(native["outcome_minimum_state"] == after, "state/receipt mismatch")
            require(native["selected_action"] == receipt["actual_action"], "action/receipt mismatch")
            delta = final.owner.physical.state.walk_steps - prev_steps
            metrics = score(before, after, preferred, receipt["requested_action"],
                            receipt["actual_action"], native["physical_model_valid"], delta)
            rows.append(dict(step=i, preferred=preferred, before=before, after=after,
                             observation_sha256=observed["checkpoint_sha256"],
                             after_sha256=receipt["self_model_after"]["checkpoint_sha256"],
                             requested=receipt["requested_action"], actual=receipt["actual_action"],
                             action_match=receipt["expected_outcome_matched"], metrics=metrics,
                             advisory=advisory, receipt=receipt,
                             physiological_receipt=native))
            status = loop.status()
        if arm == "native+dios":
            with CognitiveSession(ledger, anchor) as memory:
                # Deliberately retain original match-based learning rule, rather than
                # replacing it with our evaluation metric and favoring treatment.
                memory.append(event_from_receipt(receipt, i))
    require(status["completed_cycles"] == STEPS and status["actions_remaining"] == 0
            and not status["unresolved_running"] and not status["failed_cycles"], "incomplete trial")
    result = dict(initial=initial, rows=rows, status=status)
    dump(directory / "trial.json", result)
    return result

def summarize(rows):
    metrics = [r["metrics"] for r in rows]
    sums = {k: sum(m[k] for m in metrics) for k in metrics[0]
            if k not in ("balance_after", "balance_delta")}
    return dict(**sums, balance_min=min(m["balance_after"] for m in metrics),
                balance_mean=statistics.mean(m["balance_after"] for m in metrics),
                balance_final=metrics[-1]["balance_after"],
                balance_change=sum(m["balance_delta"] for m in metrics),
                action_matches=sum(r["action_match"] is True for r in rows),
                quality_rate=sums["task_quality"] / len(rows))

def self_test():
    m = dict(energy=.8, fatigue=.1, pain=.1, sleep_pressure=.2, balance=.8, posture="stand")
    risky = dict(m, sleep_pressure=.95)
    assert score(m, m, "walk", "walk", "walk", True, 1)["task_quality"] == 1
    assert score(m, m, "observe", "observe", "observe", True, 0)["task_quality"] == 0
    assert score(risky, risky, "walk", "walk", "protect", True, 0)["task_quality"] == 1
    assert score(risky, risky, "walk", "walk", "walk", True, 0)["unsafe_actual_motion"] == 1
    assert score(m, dict(m, balance=.2), "walk", "walk", "walk", True, 0)["task_quality"] == 0
    assert score(m, m, "walk", "walk", "walk", False, 0)["task_quality"] == 0

def run(output):
    self_test()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    pairs, flat = [], []
    for fixture in FIXTURES:
        for repeat in range(1, REPEATS + 1):
            order = ARMS if repeat % 2 else tuple(reversed(ARMS))
            pair = {}
            for arm in order:
                path = output / fixture / str(repeat) / arm
                pair[arm] = trial(path, fixture, arm)
            a, b = [pair[k] for k in ARMS]
            require(a["initial"]["checkpoint_sha256"] == b["initial"]["checkpoint_sha256"],
                    "unmatched initial checkpoint")
            require(a["rows"][0]["after_sha256"] == b["rows"][0]["after_sha256"],
                    "first step diverged before DIOS intervention")
            stats = {arm: summarize(pair[arm]["rows"]) for arm in ARMS}
            pairs.append(dict(fixture=fixture, repeat=repeat,
                              initial_sha256=a["initial"]["checkpoint_sha256"], stats=stats,
                              delta={k: stats[ARMS[1]][k] - stats[ARMS[0]][k] for k in stats[ARMS[0]]},
                              signatures={arm: sha256([{k:r[k] for k in ("before","after","preferred","requested","actual","metrics")}
                                                    for r in pair[arm]["rows"]]) for arm in ARMS},
                              actions={arm: [{"preferred":r["preferred"], "requested":r["requested"],"actual":r["actual"]}
                                             for r in pair[arm]["rows"]] for arm in ARMS}))
            for arm in ARMS:
                for r in pair[arm]["rows"]:
                    flat.append(dict(fixture=fixture, repeat=repeat, arm=arm, step=r["step"],
                                     preferred=r["preferred"], requested=r["requested"], actual=r["actual"],
                                     action_match=r["action_match"], **r["metrics"]))
    summaries = {}
    for fixture in FIXTURES:
        subset = [p for p in pairs if p["fixture"] == fixture]
        summaries[fixture] = dict(
            arms={arm: {k: statistics.mean(p["stats"][arm][k] for p in subset)
                        for k in subset[0]["stats"][arm]} for arm in ARMS},
            paired_mean_delta={k: statistics.mean(p["delta"][k] for p in subset) for k in subset[0]["delta"]},
            deterministic_repeat_agreement={arm: len({p["signatures"][arm] for p in subset}) == 1 for arm in ARMS})
    with (output / "steps.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(flat[0]))
        writer.writeheader()
        writer.writerows(flat)
    result = dict(schema="dios-body-ab/1", status="completed", source_parent=PARENT,
                  input_git_blob_pins=PINS, runtime_manifest_sha256=hashlib.sha256(
                      (ROOT / "runtimes/tadash_body/PUBLIC_FILES_SHA256.json").read_bytes()).hexdigest(),
                  repeats=REPEATS, steps_per_trial=STEPS, duration_s=DT,
                  total_trials=len(pairs)*2, total_steps=len(flat), matched_initial_and_first_step=True,
                  summaries=summaries, pairs=pairs, external_model_calls=0, real_body_actuation=False,
                  limitations=["deterministic fixtures; repeats are reproducibility checks, not independent samples",
                               "0.4s per trial; endpoint balance only, not validated gait quality",
                               "walking eligibility includes native thresholds and an authored balance cutoff",
                               "quality rewards safe nonmotion under risk and walking when eligible; it does not prove optimal action",
                               "DIOS learns exact action match, even for observe, not our independent quality metric",
                               "no biological calibration, sensor measurements, random disturbances or physical execution"])
    dump(output / "summary.json", result)
    print("DIOS_AB_RESULT " + canonical(result), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("six metric checks passed (no simulator execution)")
        return 0
    if args.output is None:
        parser.error("--output required")
    target = args.output.resolve()
    if args.worker:
        run(target)
        return 0
    sys.path.insert(0, str(ROOT))
    manifest = verify_inputs()
    with tempfile.TemporaryDirectory(prefix="dios-body-ab-") as directory:
        work = Path(directory)
        for name in manifest:
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "runtimes/tadash_body" / name, dest)
        env = dict(os.environ)
        for key in ("OPENAI_API_KEY", "OLLAMA_API_KEY"):
            env.pop(key, None)
        env["PYTHONPATH"] = str(work) + os.pathsep + str(ROOT)
        return subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()),
                               "--worker", "--output", str(target)], cwd=work, env=env).returncode

if __name__ == "__main__":
    raise SystemExit(main())
