"""Experimental cerebellar supervisor for the verified Tadash software body.

Retains native contact, tail, gas, resource and reflex dynamics. No actuator.
The lower-level supervisor is separate from the full-body terminal guard;
neither is deployed to the active runtime.
"""
import argparse
import csv
from copy import deepcopy
from dataclasses import asdict, replace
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

import dios_body_ab as ab
import dios_motor_context as mc

ROOT = ab.ROOT
PARENT = "2d962649c85de4b52c4d82e0356a2237ed5f3aee"
MOTOR_BLOB = "4037981a3922162d8622c9a78bac296aa2142d9e"
DT = .05
REPEATS = 3
ARMS = ("native", "reactive", "predictive")
SCENARIOS = {
    "locomotion": (("walk", 240, ARMS), ("slip", 280, ARMS + ("predictive-no-tail",))),
    "stress": (("pain", 60, ARMS), ("impulse", 60, ARMS)),
}

def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def margin_now(loop, env):
    from posture_step import point_margin
    contact = loop.contact.solve(loop.state.feet_m, loop._active(),
                                 loop._capture(), loop.weight, env.inactive_patches)
    margin = point_margin(contact["polygon"], loop._capture())
    require(math.isfinite(margin), "nonfinite contact margin")
    return margin, contact["feasible"]

def frame_valid(frame):
    p, b, c = frame["posture"], frame["balance"], frame["contact"]
    require(type(b["model_valid"]) is bool and type(c["constant_height_valid"]) is bool,
            "nonboolean validity")
    return (b["model_valid"] and c["constant_height_valid"] and p["phase"] != "failed"
            and not p["mechanical_simulation_terminated"])

def forecast(loop, env):
    # No access to outcome-only impulse or prescribed slip. Current declared
    # pain/contact/friction are inputs, not hidden future disturbances.
    nominal = replace(deepcopy(env), external_impulse_N_s=[0.,0.], prescribed_slip_m={})
    shadow = deepcopy(loop)
    f = shadow.step(nominal)
    valid = frame_valid(f)
    return dict(valid=valid, margin_m=f["balance"]["capture_margin_m"] if valid else None,
                phase=f["posture"]["phase"], failure=f["posture"]["failed_reason"])

class CerebellarSupervisor:
    """Reactive screen + optional one-tick counterfactual, with recovery hold.

    This is a local advisory controller; tail torques and protective steps are
    still generated, limited and paid for by the unmodified posture kernel.
    """
    def __init__(self, predictive):
        self.predictive = predictive
        self.hold = False
        self.safe_ticks = 0

    def choose(self, loop, env):
        from posture_step import norm
        if loop.state.phase == "failed":
            return None, {"reason":"terminal_mechanical_failure"}
        margin, feasible = margin_now(loop, env)
        s = loop.state
        pending = loop._pending_rest(env)
        reflex = s.reflex_recovery or s.phase == "protective_swing"
        if pending or reflex or not feasible or margin < .008:
            self.hold = True
            self.safe_ticks = 0
        elif self.hold:
            # Release only in stable double support, never during a swing.
            stable = s.phase == "double_support" and s.swing is None and norm(s.velocity_m_s) <= .05
            self.safe_ticks = self.safe_ticks+1 if stable else 0
            if self.safe_ticks >= 2:
                self.hold = False
        chosen = env
        reason = "native_goal"
        if self.hold:
            chosen = replace(env, command="stand")
            reason = "recovery_hold"
        evidence = None
        # A protective reflex in progress is never vetoed by a counterfactual.
        if self.predictive and not self.hold and env.command != "stand" and not reflex:
            proposed = forecast(loop, env)
            alternative = None
            if not proposed["valid"] or (proposed["margin_m"] < -.008 and
                                         proposed["phase"] != "protective_swing"):
                alternative = forecast(loop, replace(env,command="stand"))
                if not proposed["valid"] or (alternative["valid"] and
                    alternative["margin_m"] > proposed["margin_m"]+.002):
                    chosen = replace(env,command="stand")
                    self.hold = True
                    self.safe_ticks = 0
                    reason = ("predicted_support_loss" if alternative["valid"]
                              else "both_forecasts_unresolved")
            evidence = dict(goal=proposed, stand=alternative)
        return chosen, dict(reason=reason, pre_margin_m=margin, feasible=feasible,
                            pending_rest=pending, reflex=reflex, hold=self.hold,
                            safe_ticks=self.safe_ticks, forecasts=evidence)

def environment(name,n):
    from posture_step import GaitEnvironment, Inputs
    from run_balance_checks import environment as retained_environment
    if name == "slip":
        return retained_environment("slip_recovery",n)
    if name == "pain" and 20 <= n < 30:
        return GaitEnvironment(command="walk",body=Inputs(dt_s=DT,
                               stimuli={"knee_L":{"mechanical":.85}}))
    if name == "impulse" and n == 20:
        return GaitEnvironment(command="walk",external_impulse_N_s=[10.,0.])
    return GaitEnvironment(command="walk")

def record_frame(n, intended, chosen, f, info, before):
    from posture_step import norm
    p,b,c=f["posture"],f["balance"],f["contact"]
    valid=frame_valid(f)
    walk=p["walk_steps"]-before["walk_steps"]
    reflex=p["protective_steps"]-before["protective_steps"]
    require(walk>=0 and reflex>=0,"nonmonotonic touchdown count")
    if not valid:
        require(walk==0 and reflex==0,"invalid frame counted as touchdown")
    return dict(tick=n, time_s=p["time_s"], goal=intended.command, command=chosen.command,
                policy=info, valid=valid, phase=p["phase"], failure=p["failed_reason"],
                raw_capture_margin_m=b["capture_margin_m"],
                valid_capture_margin_m=b["capture_margin_m"] if valid else None,
                com_m=p["com_m"], velocity_m_s=p["velocity_m_s"], feet_m=p["feet_m"],
                walk_touchdowns=walk, protective_touchdowns=reflex,
                tail_angle_rad=p["tail_angle_rad"], tail_velocity_rad_s=p["tail_velocity_rad_s"],
                tail_torque_Nm=p["tail_torque_actual_Nm"],
                tail_torque_norm_Nm=norm(p["tail_torque_actual_Nm"]),
                joint_support_fraction=c["joint_support_fraction"],
                peak_pressure_kpa=max(c["pressure_kpa"].values(),default=0.),
                fuel_used_J=f["ledger"]["fuel_used_J"],
                motor_energy_J=f["ledger"]["motor_energy_J"],
                raw_protective_signal=f["pain"]["raw_protective_signal"],
                events=p["events_this_frame"],
                impulse_N_s=intended.external_impulse_N_s, slip_m=intended.prescribed_slip_m,
                declared_stimuli=intended.body.stimuli)

def trial(path,name,ticks,arm):
    from posture_step import PostureLoop
    from run_balance_checks import ConservationAudit, GasAudit, PhysicsAudit
    path.mkdir(parents=True,exist_ok=False)
    loop=PostureLoop()
    initial=ab.sha256(loop.checkpoint())
    audit=ConservationAudit(asdict(loop.body.state))
    gases=GasAudit(loop); physics=PhysicsAudit(loop)
    supervisor=None if arm=="native" else CerebellarSupervisor(arm!="reactive")
    rows=[]
    for n in range(ticks):
        require(loop.state.phase!="failed","post-failure iteration")
        intended=environment(name,n)
        if arm=="predictive-no-tail":
            intended=replace(intended,tail_enabled=False)
        if supervisor is None:
            chosen,info=intended,{"reason":"native"}
        else:
            chosen,info=supervisor.choose(loop,intended)
        require(chosen is not None,"unexpected preterminal block")
        # No controller may discard an environmental disturbance or turn off
        # the native reflex. The no-tail arm is the sole declared ablation.
        require(chosen==replace(intended,command=chosen.command),"environment modified")
        before=asdict(loop.state)
        f=loop.step(chosen)
        audit.frame(f); gases.frame(f); physics.frame(f,chosen)
        row=record_frame(n,intended,chosen,f,info,before)
        rows.append(row)
        if not row["valid"]:
            break
    last=rows[-1]
    margins=[r["valid_capture_margin_m"] for r in rows if r["valid"]]
    disturbances=[r["tick"] for r in rows if any(r["impulse_N_s"]) or r["slip_m"]]
    # Recovery is a measured stable support event, not simply positive margin.
    recovered=None
    if disturbances:
        for i in range(disturbances[0],len(rows)-1):
            two=rows[i:i+2]
            if all(r["valid"] and r["phase"]=="double_support"
                   and r["valid_capture_margin_m"]>=.008
                   and math.hypot(*r["velocity_m_s"])<=.05 for r in two):
                recovered=two[-1]["time_s"]-rows[disturbances[0]]["time_s"]+DT
                break
    report=dict(scenario=name,arm=arm,initial_sha256=initial,planned_ticks=ticks,
                executed_ticks=len(rows),valid_ticks=sum(r["valid"] for r in rows),
                terminal_failure=not last["valid"],failure_reason=last["failure"],
                first_failure_s=last["time_s"] if not last["valid"] else None,
                completed_horizon=len(rows)==ticks and last["valid"],
                walk_touchdowns=sum(r["walk_touchdowns"] for r in rows),
                protective_touchdowns=sum(r["protective_touchdowns"] for r in rows),
                suppressed_optional_ticks=sum(r["goal"]!="stand" and r["command"]=="stand" for r in rows),
                predicted_rejections=sum(r["policy"]["reason"] in ("predicted_support_loss","both_forecasts_unresolved") for r in rows),
                min_valid_margin_m=min(margins) if margins else None,
                final_valid_margin_m=last["valid_capture_margin_m"],
                recovery_time_s=recovered,
                peak_tail_torque_Nm=max(r["tail_torque_norm_Nm"] for r in rows),
                peak_tail_axis_torque_Nm=[max(abs(r["tail_torque_Nm"][k]) for r in rows) for k in range(2)],
                peak_tail_angle_rad=max(abs(v) for r in rows for v in r["tail_angle_rad"]),
                fuel_used_J=sum(r["fuel_used_J"] for r in rows),
                motor_energy_J=sum(r["motor_energy_J"] for r in rows),
                audits=dict(resource=audit.result(),gas=gases.result(),physics=physics.result()),
                trace_sha256=ab.sha256(rows))
    ab.dump(path/"trace.json",rows)
    ab.dump(path/"trial.json",report)
    return report

class TerminalBodyGuard:
    """Full-body host adapter: no extra step after persisted mechanical failure."""
    def step(self, loop, *, step, dt, preferred, external):
        body=loop.body()
        before=body.checkpoint()["sha256"]
        if body.owner.physical.state.phase=="failed":
            return dict(status="blocked_terminal_failure",selected_action=None,
                        mechanical_valid=False,walk_touchdowns=0,checkpoint_sha256=before,
                        failure_reason=body.owner.physical.state.failed_reason)
        old_steps=body.owner.physical.state.walk_steps
        loop.observe()
        receipt=mc.step_with_input(loop,step=step,dt=dt,preferred=preferred,external=external)
        require(receipt["status"]=="complete" and not receipt["replayed"],"incomplete host cycle")
        final=loop.body()
        raw=loop.engine.get(receipt["decision_id"])["actual_outcome"]["body_receipt"]["owner"]
        valid=raw["physical_model_valid"] and final.owner.physical.state.phase!="failed"
        return dict(status="valid_cycle" if valid else "mechanical_failure",
                    selected_action=receipt["actual_action"],mechanical_valid=valid,
                    walk_touchdowns=final.owner.physical.state.walk_steps-old_steps,
                    checkpoint_sha256=final.checkpoint()["sha256"],
                    failure_reason=final.owner.physical.state.failed_reason,
                    receipt=receipt,raw_owner=raw)

def host_trial(path):
    from examples.nasuraya_body_loop.host import BodyLoop
    path.mkdir(parents=True,exist_ok=False)
    db=path/"body.sqlite"
    guard=TerminalBodyGuard()
    rows=[]
    with BodyLoop.start(db,fixture="normal",mode="bounded",max_actions=6) as loop:
        initial=loop.body().checkpoint()["sha256"]
    for i in range(1,7):
        with BodyLoop(db) as loop:
            before=loop.status()
            r=guard.step(loop,step=i,dt=.5,preferred="walk",external=mc.external_for("pulse",i))
            after=loop.status()
            if r["status"]=="blocked_terminal_failure":
                require(before==after,"blocked command changed body or action budget")
            rows.append(dict(step=i,budget_before=before["actions_remaining"],
                             budget_after=after["actions_remaining"],**r))
    failures=[r for r in rows if r["status"]=="mechanical_failure"]
    blocked=[r for r in rows if r["status"]=="blocked_terminal_failure"]
    require(len(failures)==1 and len(blocked)>0,"previous terminal failure not reproduced")
    require(all(r["checkpoint_sha256"]==failures[0]["checkpoint_sha256"] for r in blocked),
            "terminal state changed")
    result=dict(initial_sha256=initial,executed_cycles=6-len(blocked),blocked_cycles=len(blocked),
                failure_step=failures[0]["step"],failure_reason=failures[0]["failure_reason"],
                block_preserved_state_and_budget=True,rows=rows)
    ab.dump(path/"trial.json",result)
    return result

def policy_tests():
    from posture_step import PostureLoop,GaitEnvironment,Inputs
    a=PostureLoop()
    env=GaitEnvironment(command="walk",external_impulse_N_s=[10.,0.])
    start=ab.sha256(a.checkpoint())
    first=forecast(a,env)
    require(first==forecast(a,replace(env,external_impulse_N_s=[0.,0.])),
            "forecast leaked future impulse")
    require(start==ab.sha256(a.checkpoint()),"forecast mutated real body")
    sup=CerebellarSupervisor(True)
    risky=replace(env,body=Inputs(dt_s=DT,stimuli={"knee_L":{"mechanical":.85}}))
    chosen,info=sup.choose(a,risky)
    require(chosen.command=="stand" and info["hold"],"risk did not hold")
    chosen,info=sup.choose(a,env)
    require(chosen.command=="stand","released after only one safe sample")
    chosen,info=sup.choose(a,env)
    require(chosen.command=="walk","did not release on second safe sample")
    a.state.phase="failed";a.state.failed_reason="declared_policy_probe"
    chosen,info=sup.choose(a,env)
    require(chosen is None,"failed body was commanded")
    return ["no_future_impulse_leak","forecast_nonmutation","risk_hold",
            "one_safe_sample_not_enough","two_safe_samples_release","terminal_block"]

def run(output,suite):
    policy=policy_tests()
    output.mkdir(mode=0o700,parents=True,exist_ok=False)
    reports=[];errors=[]
    if suite=="host":
        for rep in range(1,REPEATS+1):
            try:
                r=host_trial(output/"host"/str(rep));reports.append(dict(repeat=rep,**r))
            except Exception as exc:
                errors.append(dict(repeat=rep,error=type(exc).__name__+": "+str(exc)))
        require(len({r["initial_sha256"] for r in reports})<=1,"host initial mismatch")
        summaries={"host":[{k:v for k,v in r.items() if k!="rows"} for r in reports]}
    else:
        for name,ticks,arms in SCENARIOS[suite]:
            for rep in range(1,REPEATS+1):
                order=arms[rep-1:]+arms[:rep-1]
                pair=[]
                for arm in order:
                    try:
                        r=trial(output/name/str(rep)/arm,name,ticks,arm)
                        row=dict(repeat=rep,**r);reports.append(row);pair.append(row)
                    except Exception as exc:
                        err=dict(scenario=name,repeat=rep,arm=arm,error=type(exc).__name__+": "+str(exc))
                        errors.append(err);print("TRIAL_ERROR "+ab.canonical(err),flush=True)
                require(len({r["initial_sha256"] for r in pair})<=1,"unmatched initial state")
        summaries={}
        for name,ticks,arms in SCENARIOS[suite]:
            summaries[name]={}
            for arm in arms:
                rows=[r for r in reports if r["scenario"]==name and r["arm"]==arm]
                if not rows:continue
                numeric=("executed_ticks","valid_ticks","walk_touchdowns","protective_touchdowns",
                         "suppressed_optional_ticks","predicted_rejections","peak_tail_torque_Nm",
                         "fuel_used_J","motor_energy_J")
                out={k:statistics.mean(r[k] for r in rows) for k in numeric}
                for k in ("min_valid_margin_m","final_valid_margin_m","recovery_time_s","first_failure_s"):
                    vals=[r[k] for r in rows if r[k] is not None]
                    out[k]=statistics.mean(vals) if vals else None
                out.update(repeats=len(rows),failed=sum(r["terminal_failure"] for r in rows),
                           horizons_completed=sum(r["completed_horizon"] for r in rows),
                           reasons=[r["failure_reason"] for r in rows],
                           deterministic_agreement=len({r["trace_sha256"] for r in rows})==1)
                summaries[name][arm]=out
        if reports:
            with (output/"trials.csv").open("w",newline="") as stream:
                flat=[{k:v for k,v in r.items() if k not in ("audits","peak_tail_axis_torque_Nm")} for r in reports]
                writer=csv.DictWriter(stream,fieldnames=list(flat[0]));writer.writeheader();writer.writerows(flat)
    result=dict(schema="nasuraya-cerebellum/0.1",suite=suite,
                status="incomplete" if errors else "completed",parent=PARENT,
                repeats=REPEATS,completed_trials=len(reports),
                policy_checks=policy,summaries=summaries,errors=errors,
                real_body_actuation=False,external_model_calls=0,
                limitations=["lower-level PostureLoop uses the retained default design, not an independently calibrated body",
                             "predictive comparison is one tick using the same model; no independent biological validation",
                             "stand request does not guarantee recovery; terminal failure stops integration",
                             "tail-off ablation tests the existing tail controller, not a new torque law",
                             "full-body adapter tests terminal validity only, not integration of the predictive supervisor",
                             "fixed .008 m / .05 m/s / two-sample thresholds are authored; repeated runs are deterministic"])
    ab.dump(output/"summary.json",result)
    print("CEREBELLUM_RESULT "+ab.canonical(result),flush=True)
    return 1 if errors else 0

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--suite",choices=("locomotion","stress","host"),required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    a=p.parse_args()
    target=a.output.resolve()
    if a.worker:
        # Import the verified native module to establish its retained V09/V08/V06 import paths.
        import unified_body_v2
        return run(target,a.suite)
    sys.path.insert(0,str(ROOT))
    b=(ROOT/"tools/dios_motor_context.py").read_bytes()
    require(hashlib.sha1(("blob %d\0"%len(b)).encode()+b).hexdigest()==MOTOR_BLOB,"motor source changed")
    manifest=ab.verify_inputs()
    with tempfile.TemporaryDirectory(prefix="cerebellum-") as directory:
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
