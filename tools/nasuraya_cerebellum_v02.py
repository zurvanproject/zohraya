"""Matched, source-verified experiments for cerebellum v0.2 load allocation.

Run with the pinned requirements, then --suite core or --suite transfer.
All perturbations are declared simulator inputs; no external model or actuator.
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
import platform
import shutil
import subprocess
import sys
import tempfile

import nasuraya_cerebellum as cb

ROOT=cb.ROOT
PARENT="a813e2888e203b6215378c11c9bd161da4833cc6"
BASE_BLOB="c484bae0753e93e1e53c6e3fde65c9eaaa8364cb"
ARMS=("native", "v01", "load")
DT=.05
REPEATS=3
# Development and transfer cases are kept separate. The original severe pulse
# and slip remain unchanged. Durations are scenario data, never policy inputs.
CASES={
    "walk":dict(ticks=240),
    "slip":dict(ticks=280),
    "impulse":dict(ticks=60),
    "pain055":dict(ticks=240,hazard=.55,onset=20,duration=10,side="L"),
    "pain060":dict(ticks=240,hazard=.60,onset=20,duration=10,side="L"),
    "pain064":dict(ticks=60,hazard=.64,onset=20,duration=10,side="L"),
    "pain085":dict(ticks=60,hazard=.85,onset=20,duration=10,side="L"),
    "unseen057":dict(ticks=240,hazard=.57,onset=26,duration=7,side="L"),
    "right060":dict(ticks=240,hazard=.60,onset=20,duration=10,side="R"),
    "long060":dict(ticks=240,hazard=.60,onset=20,duration=20,side="L"),
    "tendon050":dict(ticks=240,tendon=.50,onset=20,duration=10,side="L"),
}
SUITES={
    "core":("walk","slip","impulse","pain055","pain060","pain064","pain085"),
    "transfer":("unseen057","right060","long060","tendon050"),
    "ablation":("pain060",),
}


def environment(name, n):
    from posture_step import GaitEnvironment, Inputs
    case=CASES[name]
    if name in ("walk","slip","impulse"):
        return cb.environment(name,n)
    active=case["onset"]<=n<case["onset"]+case["duration"]
    stimuli={"knee_"+case["side"]:{"mechanical":case["hazard"]}} if active and "hazard" in case else {}
    tendon={"ankle_"+case["side"]:case["tendon"]} if active and "tendon" in case else {}
    return GaitEnvironment(command="walk",body=Inputs(dt_s=DT,stimuli=stimuli,tendon_integrity=tendon))


def arms_for(suite):
    if suite=="ablation":
        return ("load", "load-disabled", "native-no-tail", "load-no-tail")
    return ARMS


def trial(directory, name, arm):
    from cerebellum_load_control import LoadAwareLoop, LoadController, JOINTS, frame_digest, session_checkpoint
    from posture_step import PostureLoop
    from run_balance_checks import ConservationAudit, GasAudit, PhysicsAudit
    directory.mkdir(parents=True,exist_ok=False)
    allocated=arm.startswith("load")
    loop=LoadAwareLoop() if allocated else PostureLoop()
    controller=(LoadController(allocation_enabled=arm!="load-disabled") if allocated else
                cb.CerebellarSupervisor(True) if arm=="v01" else None)
    initial=cb.ab.sha256(loop.checkpoint())
    audits=(ConservationAudit(asdict(loop.body.state)),GasAudit(loop),PhysicsAudit(loop))
    rows=[]
    for n in range(CASES[name]["ticks"]):
        cb.require(loop.state.phase!="failed","post-failure physical iteration")
        intended=environment(name,n)
        if arm.endswith("no-tail"):
            intended=replace(intended,tail_enabled=False)
        allocation=None
        if allocated:
            chosen,allocation,policy=controller.choose(loop,intended)
            loop.allocation=allocation
        elif controller:
            chosen,policy=controller.choose(loop,intended)
        else:
            chosen,policy=intended,dict(reason="native")
        cb.require(chosen is not None,"unexpected terminal block")
        cb.require(chosen==replace(intended,command=chosen.command),"controller changed sensory input")
        before=asdict(loop.state)
        frame=loop.step(chosen)
        audits[0].frame(frame);audits[1].frame(frame);audits[2].frame(frame,chosen)
        row=cb.record_frame(n,intended,chosen,frame,policy,before)
        contact=frame["contact"];motor=frame["motor"]
        required=contact.get("required_normal_N",contact["normal_N"])
        row.update(
            frame_sha256=frame_digest(frame),
            joint_requests_N={c:motor["postural_requests_N"][c] for c in JOINTS},
            joint_delivered_N={c:motor["postural_force_N"][c] for c in JOINTS},
            joint_capacity_N={c:motor["capacity_N"][c] for c in JOINTS},
            joint_guard_fraction={c:motor["hazard_fraction_cap"][c] for c in JOINTS},
            guarded_capacity_N={c:motor["capacity_N"][c]*motor["hazard_fraction_cap"][c] for c in JOINTS},
            regional_hazard=motor["regional_hazard"],latched=frame["state"]["latched"],
            priority_fractions=motor["priority_fractions"],critical_stop=motor["critical_stop"],
            systemic_stop=motor["systemic_stop"],
            fuel_remaining_J=frame["state"]["fuel_J"],reserve_remaining_J=frame["state"]["reserve_J"],
            reserve_used_J=frame["ledger"]["reserve_used_J"],
            free_water_L=frame["state"]["free_water_L"],heat_J=frame["state"]["heat_J"],
            oxygen_L=frame["respiration"]["state"]["usable_o2_L"],
            cop_m=frame["balance"]["center_of_pressure_m"],
            normal_N=contact["normal_N"],required_normal_N=required,
            required_by_foot_N={s:sum(required[p["id"]] for p in contact["patches"] if p["side"]==s) for s in ("L","R")},
            patches=contact["patches"],pressure_kpa=contact["pressure_kpa"],
            allocation=contact.get("load_allocation"),selected_prior=allocation,
            declared_tendon_integrity=intended.body.tendon_integrity)
        if allocation:
            cb.require(row["allocation"] is not None,"chosen allocation not applied")
            expected=policy["selected_forecast"]["frame_sha256"]
            hidden=any(intended.external_impulse_N_s) or intended.prescribed_slip_m
            row["forecast_matches_execution"]=None if hidden else expected==row["frame_sha256"]
            cb.require(hidden or row["forecast_matches_execution"],"selected forecast/execution mismatch")
        rows.append(row)
        if not row["valid"]:
            break
    final=rows[-1]
    completed=len(rows)==CASES[name]["ticks"] and final["valid"]
    valid=[r for r in rows if r["valid"]]
    intervention=[r for r in rows if r["allocation"]]
    end_pulse=(CASES[name].get("onset",0)+CASES[name].get("duration",0))*DT
    # Two stable measured samples for slip; completed motion is scored separately.
    recovered=None
    disturbances=[i for i,r in enumerate(rows) if any(r["impulse_N_s"]) or r["slip_m"]]
    if disturbances:
        start=disturbances[0]
        for i in range(start,len(rows)-1):
            pair=rows[i:i+2]
            if all(r["valid"] and r["phase"]=="double_support" and r["valid_capture_margin_m"]>=.008
                   and math.hypot(*r["velocity_m_s"])<=.05 for r in pair):
                recovered=pair[-1]["time_s"]-rows[start]["time_s"]+DT
                break
    result=dict(scenario=name,arm=arm,initial_sha256=initial,planned_ticks=CASES[name]["ticks"],
        executed_ticks=len(rows),valid_ticks=len(valid),completed_horizon=completed,
        failure_reason=final["failure"],failure_time_s=None if final["valid"] else final["time_s"],
        walk_touchdowns=sum(r["walk_touchdowns"] for r in rows),
        touchdowns_after_pulse=sum(r["walk_touchdowns"] for r in rows if r["time_s"]>end_pulse),
        protective_touchdowns=sum(r["protective_touchdowns"] for r in rows),recovery_time_s=recovered,
        allocation_ticks=len(intervention),
        optimizer_calls=sum(len(r["policy"].get("optimizations",[])) for r in rows),
        numerical_solver_calls=sum("iterations" in o for r in rows for o in r["policy"].get("optimizations",[])),
        minimum_valid_support=min(r["joint_support_fraction"] for r in valid) if valid else None,
        minimum_valid_margin_m=min(r["valid_capture_margin_m"] for r in valid) if valid else None,
        max_pressure_kpa=max(r["peak_pressure_kpa"] for r in rows),
        max_optimized_pressure_kpa=max((r["peak_pressure_kpa"] for r in intervention),default=None),
        max_global_cop_delta_m=max((math.dist(r["cop_m"],r["allocation"]["native_cop_m"]) for r in intervention),default=0.),
        peak_tail_torque_Nm=max(r["tail_torque_norm_Nm"] for r in rows),
        fuel_used_J=sum(r["fuel_used_J"] for r in rows),reserve_used_J=sum(r["reserve_used_J"] for r in rows),
        motor_energy_J=sum(r["motor_energy_J"] for r in rows),
        audits=dict(resource=audits[0].result(),gas=audits[1].result(),physics=audits[2].result()),
        trace_sha256=cb.ab.sha256(rows),frame_sequence_sha256=cb.ab.sha256([r["frame_sha256"] for r in rows]))
    cb.ab.dump(directory/"trace.json",rows)
    cb.ab.dump(directory/"trial.json",result)
    if allocated:
        cb.ab.dump(directory/"checkpoint.json",session_checkpoint(loop,controller,len(rows)))
        if not final["valid"]:
            checkpoint=loop.checkpoint();controller_checkpoint=controller.checkpoint()
            chosen,prior,info=controller.choose(loop,environment(name,len(rows)))
            cb.require(chosen is None and prior is None and loop.checkpoint()==checkpoint and
                       controller.checkpoint()==controller_checkpoint,"terminal retry changed state")
    return result


def run(output,suite,repeats):
    import numpy,scipy
    from cerebellum_load_control import CONFIG, fingerprint
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    reports=[];errors=[]
    arms=arms_for(suite)
    for name in SUITES[suite]:
        for rep in range(1,repeats+1):
            order=arms[(rep-1)%len(arms):]+arms[:(rep-1)%len(arms)]
            paired=[]
            for arm in order:
                try:
                    result=trial(output/name/str(rep)/arm,name,arm)
                    row=dict(repeat=rep,**result);reports.append(row);paired.append(row)
                except Exception as exc:
                    errors.append(dict(scenario=name,arm=arm,repeat=rep,error=type(exc).__name__+": "+str(exc)))
                    print("TRIAL_ERROR "+cb.ab.canonical(errors[-1]),flush=True)
            cb.require(len({r["initial_sha256"] for r in paired})<=1,"unmatched initial body")
            print("PAIR_COMPLETED "+cb.ab.canonical(dict(scenario=name,repeat=rep,trials=len(paired))),flush=True)
    summaries={}
    for name in SUITES[suite]:
        summaries[name]={}
        for arm in arms:
            rs=[r for r in reports if r["scenario"]==name and r["arm"]==arm]
            if not rs:continue
            summaries[name][arm]=dict(repeats=len(rs),horizons_completed=sum(r["completed_horizon"] for r in rs),
                deterministic_agreement=len({r["trace_sha256"] for r in rs})==1,
                result={k:v for k,v in rs[0].items() if k not in ("repeat","audits")})
    if reports:
        flat=[{k:v for k,v in r.items() if k!="audits"} for r in reports]
        with (output/"trials.csv").open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(flat[0]));writer.writeheader();writer.writerows(flat)
    result=dict(schema="nasuraya-cerebellum/0.2",suite=suite,status="incomplete" if errors else "completed",
        source_parent=PARENT,baseline_git_blob=BASE_BLOB,controller_sha256=fingerprint(),
        runtime_manifest_sha256=hashlib.sha256((ROOT/"runtimes/tadash_body/PUBLIC_FILES_SHA256.json").read_bytes()).hexdigest(),
        configuration=CONFIG,scenarios={n:CASES[n] for n in SUITES[suite]},arms=list(arms),repeats=repeats,
        versions=dict(python=platform.python_version(),numpy=numpy.__version__,scipy=scipy.__version__),
        completed_trials=len(reports),executed_ticks=sum(r["executed_ticks"] for r in reports),
        valid_ticks=sum(r["valid_ticks"] for r in reports),summaries=summaries,errors=errors,
        real_body_actuation=False,external_model_calls=0,
        limitations=["same retained 195 kg reduced simulator; no biological calibration",
            "one-tick same-model forecasts; numerical candidates are not guarantees or global infeasibility proofs",
            "controller sees current pain/friction/tendon inputs, never outcome-only impulse/slip or pulse ending",
            "native global CoP and tail law retained; new patch allocation, no active spine degree of freedom",
            "three repeats measure reproducibility, not independent samples",
            "completed boundary checkpoint recovery; no transactional integration into full-body host",
            "shorter failed trials cannot be interpreted as more energy efficient"])
    cb.ab.dump(output/"summary.json",result)
    print("CEREBELLUM_V02_RESULT "+cb.ab.canonical(result),flush=True)
    return 1 if errors else 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite",choices=tuple(SUITES),required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--repeats",type=int,default=REPEATS)
    parser.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    cb.require(1<=args.repeats<=3,"repeats must be 1..3")
    target=args.output.resolve()
    if args.worker:
        import unified_body_v2
        return run(target,args.suite,args.repeats)
    sys.path.insert(0,str(ROOT))
    for path,expected in (("tools/nasuraya_cerebellum.py",BASE_BLOB),
                          ("tools/dios_motor_context.py",cb.MOTOR_BLOB),
                          ("tools/dios_body_ab.py",cb.mc.BASE_BLOB)):
        b=(ROOT/path).read_bytes()
        cb.require(hashlib.sha1(("blob %d\0"%len(b)).encode()+b).hexdigest()==expected,"source pin changed: "+path)
    manifest=cb.ab.verify_inputs()
    with tempfile.TemporaryDirectory(prefix="cerebellum-load-") as temp:
        work=Path(temp)
        for name in manifest:
            destination=work/name;destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/"runtimes/tadash_body"/name,destination)
        env=dict(os.environ)
        for key in ("OPENAI_API_KEY","OLLAMA_API_KEY"):env.pop(key,None)
        env["PYTHONPATH"]=str(work)+os.pathsep+str(ROOT)
        return subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",
            "--suite",args.suite,"--repeats",str(args.repeats),"--output",str(target)],cwd=work,env=env).returncode


if __name__=="__main__":
    raise SystemExit(main())
