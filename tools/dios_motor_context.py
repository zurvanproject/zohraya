"""DIOS motor context v0.2: bounded advisory experiment, no actuator.
Four arms isolate state screening from durable context. Core repeats the old
fixture; stress adds identical declared inputs through the real native adapter.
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
from unittest.mock import patch

import dios_body_ab as ab

ROOT = ab.ROOT
BASE_BLOB = "8f24daeae433cd4202496ffe077951e719eafd2e"
ARMS = ("native", "dios-v1", "state-only", "dios-context")
SCENARIOS = {
    "core": (("normal", "normal", 4, .1), ("sleep", "sleep", 4, .1)),
    "stress": (("pulse", "normal", 6, .5),),
}
# Claim A = readiness screen passed; B = not passed.
# Different scopes distinguish pre-action readiness from post-action evidence.
PRE, POST, CLAIM = 2, 3, 1
REPEATS = 3

def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def put(memory, scope, step, ready):
    from examples.dios_nous.cognition import EvidenceEvent
    require(type(ready) is bool and type(step) is int and step >= 1, "invalid screen event")
    # Same source root: all observations come from one synthetic simulator.
    memory.append(EvidenceEvent(2 * step - (scope == PRE), scope, CLAIM,
                                "A" if ready else "B", step, 1))

def get(memory, scope, step):
    from examples.dios_nous.integration import critical_review
    result = critical_review(memory, scope=scope, claim=CLAIM, as_of=step, proposal="A")
    require(result["execution_permitted"] is False, "advisory boundary lost")
    e = result["evidence_review"]
    # A previous value from an older epoch cannot stand in for a missing step.
    ids = e["supporting_event_ids"] + e["opposing_event_ids"]
    expected = 2 * step - (scope == PRE)
    if ids != [expected]:
        return None
    return e["decision"]

def context_preference(memory, step, ready):
    previous_pre = get(memory, PRE, step-1) if step > 1 else None
    previous_post = get(memory, POST, step-1) if step > 1 else None
    put(memory, PRE, step, ready)
    current = get(memory, PRE, step)
    if current != "A":
        reason = "current_screen_not_passed"
    elif step > 1 and (previous_pre != "A" or previous_post != "A"):
        reason = "await_second_safe_observation"
    else:
        reason = "current_and_context_ready"
    return ("walk" if reason == "current_and_context_ready" else "observe",
            dict(reason=reason, current=current, previous_pre=previous_pre,
                 previous_post=previous_post))

def post_ready(after, requested, actual, model_valid):
    # Success of observe is deliberately irrelevant. A rejected walk supplies
    # contrary evidence even if the numeric screen alone looks favorable.
    return bool(ab.walking_eligible(after) and model_valid
                and not (requested == "walk" and actual != "walk"))

def external_for(scenario, step):
    if scenario != "pulse":
        return {}
    if step == 2:
        return {"native":{"origin_level":"B", "unexpected_impulse_N_s":[10.,0.]}}
    if step == 3:
        return {"native":{"origin_level":"B","pain":[{"id":"declared-pain-pulse",
            "location":"knee_L","intensity":.85,"quality":"pressure",
            "cause":"synthetic challenge","duration_s":.5}]}}
    return {}

def measure(body):
    from posture_step import point_margin
    p = body.owner.physical
    contact = p.contact.solve(p.state.feet_m, p._active(), p._capture(), p.weight, {})
    margin = point_margin(contact["polygon"], p._capture())
    stocks = body.owner.body()["finite_stocks"]
    require(math.isfinite(margin), "nonfinite capture margin")
    return dict(margin_m=margin, walk_steps=p.state.walk_steps,
                protective_steps=p.state.protective_steps,
                stock_J=stocks["fuel_J"]+stocks["reserve_J"])

def step_with_input(loop, *, step, dt, preferred, external):
    # Preserve the original host's observation token, action budget, replay and
    # locking. Bind only the identical declared environment input to its real
    # ReflectiveBody adapter; no execution result is mocked.
    native_cycle = loop.adapter.cycle
    def bound_cycle(request, *, at_utc, duration_s):
        return native_cycle(request, at_utc=at_utc, duration_s=duration_s, external=external)
    with patch.object(loop.adapter, "cycle", side_effect=bound_cycle):
        return loop.step(decision_id="motor-step-"+str(step), duration_s=dt,
                         preferred_action=preferred)

def trial(directory, scenario, fixture, steps, dt, arm):
    from examples.nasuraya_body_loop.host import BodyLoop
    from examples.nasuraya_body_loop.dios_rehearsal import event_from_receipt, review, preference_from_review
    from examples.dios_nous.cognition import CognitiveSession
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    db, ledger, anchor = (directory / n for n in ("body.sqlite","dios.sqlite","dios.anchor"))
    rows = []
    with BodyLoop.start(db, fixture=fixture, mode="bounded", max_actions=steps) as loop:
        initial = loop.observe()
    for i in range(1, steps+1):
        external = external_for(scenario, i)
        with BodyLoop(db) as loop:
            observed = loop.observe()
            current = observed["minimum_state"]
            ready = ab.walking_eligible(current)
            preferred, advisory = "walk", None
            if arm == "dios-v1" and i > 1:
                with CognitiveSession(ledger, anchor) as memory:
                    advisory = review(memory,i-1)
                    preferred = preference_from_review(advisory)
            elif arm == "state-only":
                preferred = "walk" if ready else "observe"
            elif arm == "dios-context":
                with CognitiveSession(ledger, anchor) as memory:
                    preferred, advisory = context_preference(memory,i,ready)
            pre = measure(loop.body())
            receipt = step_with_input(loop,step=i,dt=dt,preferred=preferred,external=external)
            require(receipt["status"]=="complete" and not receipt["replayed"],"incomplete step")
            record = loop.engine.get(receipt["decision_id"])
            native = record["actual_outcome"]["body_receipt"]["owner"]
            final = loop.body()
            after = receipt["self_model_after"]["minimum_state"]
            require(native["outcome_minimum_state"]==after and native["selected_action"]==receipt["actual_action"],
                    "receipt mismatch")
            end = measure(final)
            requested, actual = receipt["requested_action"], receipt["actual_action"]
            valid = native["physical_model_valid"]
            metrics = ab.score(native["before_selection"],after,preferred,requested,actual,valid,
                               end["walk_steps"]-pre["walk_steps"])
            audit = native["resource_and_gas_audit"]["independent_accounting_audits"]["physics"]
            metrics.update(observed_unsafe_preference=int(not ready and preferred=="walk"),
                           observed_ready_pause=int(ready and preferred!="walk"),
                           protective_touchdowns=end["protective_steps"]-pre["protective_steps"],
                           invalid_frames=audit["declared_failure_frames"], physical_frames=audit["frames"],
                           capture_margin_m=end["margin_m"],
                           net_stock_debit_J=pre["stock_J"]-end["stock_J"])
            rows.append(dict(step=i,observed=current,before=native["before_selection"],after=after,
                             observation_sha256=observed["checkpoint_sha256"],
                             after_sha256=receipt["self_model_after"]["checkpoint_sha256"],
                             preferred=preferred,requested=requested,actual=actual,
                             external=external,advisory=advisory,metrics=metrics,receipt=receipt,
                             physiological_receipt=native,post_screen=post_ready(after,requested,actual,valid)))
            status=loop.status()
        if arm in ("dios-v1","dios-context"):
            with CognitiveSession(ledger,anchor) as memory:
                if arm=="dios-v1":
                    memory.append(event_from_receipt(receipt,i))
                else:
                    put(memory,POST,i,rows[-1]["post_screen"])
        ab.dump(directory/"progress.json",dict(initial=initial,rows=rows,status=status))
    require(status["completed_cycles"]==steps and status["actions_remaining"]==0 and
            not status["unresolved_running"] and not status["failed_cycles"],"incomplete trial")
    result=dict(initial=initial,rows=rows,status=status)
    ab.dump(directory/"trial.json",result)
    (directory/"progress.json").unlink()
    return result

def summarize(rows):
    # Numeric capture margin is not clamped to the old balance score. This is
    # sampled at step endpoints, not a sub-tick minimum.
    metrics=[r["metrics"] for r in rows]
    nonadd={"balance_after","balance_delta","capture_margin_m"}
    sums={k:sum(m[k] for m in metrics) for k in metrics[0] if k not in nonadd}
    return dict(**sums, balance_min=min(m["balance_after"] for m in metrics),
                endpoint_margin_min_m=min(m["capture_margin_m"] for m in metrics),
                endpoint_margin_final_m=metrics[-1]["capture_margin_m"],
                quality_rate=sums["task_quality"]/len(rows))

def policy_tests():
    from examples.dios_nous.cognition import CognitiveSession
    # Authored readiness sequences exercise semantics, not body physiology.
    cases=[
        ("persist_risk", [False,False,False], [False,False,False], ["observe"]*3),
        ("release_after_two_safe", [False,True,True], [False,True,True], ["observe","observe","walk"]),
        ("recurrent_risk", [True,False,True,False,True,True], [True,False,True,False,True,True],
         ["walk","observe","observe","observe","observe","walk"]),
        ("walk_veto_even_when_screen_safe", [True,True,True], [False,True,True], ["walk","observe","walk"]),
        ("stable_safe", [True,True,True], [True,True,True], ["walk"]*3),
        ("missing_post_no_stale_fallback", [True,True,True], [True,None,True], ["walk","walk","observe"]),
    ]
    results={}
    with tempfile.TemporaryDirectory() as temp:
        for name,pre,post,expected in cases:
            d=Path(temp)/name;d.mkdir()
            db,anchor=d/"memory.sqlite",d/"anchor"
            actual=[]
            for i,(before,after) in enumerate(zip(pre,post),1):
                with CognitiveSession(db,anchor) as memory:
                    decision,_=context_preference(memory,i,before)
                    actual.append(decision)
                if after is not None:
                    with CognitiveSession(db,anchor) as memory:
                        put(memory,POST,i,after)
            require(actual==expected, name+" failed: "+repr(actual))
            results[name]=actual
    # A matched observe while high sleep pressure persists cannot clear risk.
    m=dict(energy=.8,fatigue=.1,pain=.1,sleep_pressure=.95,balance=.8,posture="double_support")
    require(not post_ready(m,"observe","observe",True),"observe falsely cleared risk")
    require(not post_ready(dict(m,sleep_pressure=.2),"walk","protect",True),"veto ignored")
    return results

def run(output,suite):
    policy=policy_tests()
    output.mkdir(mode=0o700,parents=True,exist_ok=False)
    pairs, flat, errors = [], [], []
    for scenario,fixture,steps,dt in SCENARIOS[suite]:
        for repeat in range(1,REPEATS+1):
            order=ARMS[repeat-1:]+ARMS[:repeat-1]
            pair={}
            for arm in order:
                try:
                    pair[arm]=trial(output/scenario/str(repeat)/arm,scenario,fixture,steps,dt,arm)
                except Exception as exc:
                    errors.append(dict(scenario=scenario,repeat=repeat,arm=arm,
                                       error=type(exc).__name__+": "+str(exc)))
                    print("TRIAL_ERROR "+ab.canonical(errors[-1]),flush=True)
            hashes={r["initial"]["checkpoint_sha256"] for r in pair.values()}
            require(len(hashes)<=1,"initial state mismatch")
            stats={arm:summarize(result["rows"]) for arm,result in pair.items()}
            signatures={arm:ab.sha256([{k:r[k] for k in ("observed","before","after","preferred","requested","actual","metrics")}
                         for r in result["rows"]]) for arm,result in pair.items()}
            pairs.append(dict(scenario=scenario,repeat=repeat,initial_sha256=next(iter(hashes),None),
                              stats=stats,signatures=signatures))
            for arm,result in pair.items():
                for r in result["rows"]:
                    flat.append(dict(scenario=scenario,repeat=repeat,arm=arm,step=r["step"],
                                     preferred=r["preferred"],requested=r["requested"],actual=r["actual"],
                                     reason=(r["advisory"] or {}).get("reason",""),
                                     **r["metrics"]))
    summaries={}
    for scenario,*_ in SCENARIOS[suite]:
        group=[p for p in pairs if p["scenario"]==scenario]
        complete=[p for p in group if set(p["stats"])==set(ARMS)]
        summaries[scenario]={"complete_matched_repeats":len(complete),"arms":{},
                             "repeat_agreement":{}}
        if complete:
            for arm in ARMS:
                summaries[scenario]["arms"][arm]={k:statistics.mean(p["stats"][arm][k] for p in complete)
                    for k in complete[0]["stats"][arm]}
                summaries[scenario]["repeat_agreement"][arm]=len({p["signatures"][arm] for p in complete})==1
    if flat:
        with (output/"steps.csv").open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(flat[0]));writer.writeheader();writer.writerows(flat)
    result=dict(schema="dios-motor-context/0.2",suite=suite,status="incomplete" if errors else "completed",
                planned_trials=len(SCENARIOS[suite])*REPEATS*len(ARMS),
                completed_trials=sum(len(p["stats"]) for p in pairs),completed_steps=len(flat),
                policy_tests=policy,summaries=summaries,pairs=pairs,errors=errors,
                base_script_blob=BASE_BLOB,source_pins=ab.PINS,real_body_actuation=False,external_model_calls=0,
                limitations=["same deterministic simulator and authored screen; no empirical physiology",
                             "state-only arm controls for the screen; context adds prior pre/post evidence",
                             "two safe observations are an authored recovery rule, not learned weights",
                             "stress pulse combines impulse and transient pain; no causal isolation between them",
                             "capture margin sampled at endpoints; no substep minimum",
                             "net stock debit is not locomotion-specific energy; repeats are not independent samples"])
    ab.dump(output/"summary.json",result)
    print("DIOS_MOTOR_RESULT "+ab.canonical(result),flush=True)
    return 1 if errors else 0

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite",choices=tuple(SCENARIOS),default="core")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    a=p.parse_args()
    target=a.output.resolve()
    if a.worker:
        return run(target,a.suite)
    sys.path.insert(0,str(ROOT))
    b=(ROOT/"tools/dios_body_ab.py").read_bytes()
    require(hashlib.sha1(("blob %d\0"%len(b)).encode()+b).hexdigest()==BASE_BLOB,
            "original ablation source changed")
    manifest=ab.verify_inputs()
    with tempfile.TemporaryDirectory(prefix="dios-motor-context-") as directory:
        work=Path(directory)
        for name in manifest:
            dest=work/name;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/"runtimes/tadash_body"/name,dest)
        env=dict(os.environ)
        for key in ("OPENAI_API_KEY","OLLAMA_API_KEY"):env.pop(key,None)
        env["PYTHONPATH"]=str(work)+os.pathsep+str(ROOT)
        return subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",
                               "--suite",a.suite,"--output",str(target)],cwd=work,env=env).returncode

if __name__=="__main__":
    raise SystemExit(main())
