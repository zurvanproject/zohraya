"""Experimental pressure allocation for the retained 195 kg Tadash plant.

Native contact geometry, global CoP, dynamics, guards and energy accounting
remain authoritative. Only redundant patch normal loads are controlled.
Import after the verified native runtime has established its import paths.
"""
from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
import math
from pathlib import Path

import numpy as np
import scipy
from scipy.optimize import minimize

from contacts import ContactModel, solve3
from posture_step import PostureLoop, PostureState
import nasuraya_cerebellum as cb

SCHEMA = "nasuraya-load-controller/0.2"
CONFIG = dict(pressure_kpa=299.9, minimum_foot_share=.05,
              support_fraction=.999, max_iterations=120, solver_ftol=1e-10)
JOINTS = tuple(j+"_"+s for s in ("L", "R") for j in ("hip", "knee", "ankle"))


def fingerprint():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def dependency_identity():
    return dict(v01_sha256=hashlib.sha256(Path(cb.__file__).read_bytes()).hexdigest(),
                ab_sha256=hashlib.sha256(Path(cb.ab.__file__).read_bytes()).hexdigest(),
                numpy=np.__version__, scipy=scipy.__version__)


def constrained_weights(patches, caps, target, priors):
    """Project a declared prior onto native total-force and moment constraints.

    Uses the retained solver's bounded weighted-least-squares construction,
    with an explicit controller prior instead of its fixed pad/toe prior.
    Failure returns no allocation; it never relaxes a physical constraint.
    """
    n = len(patches)
    areas = [p["area_m2"] for p in patches]
    a = [[1., *p["xy"]] for p in patches]
    goal = [1., *target]
    fixed = {}
    for _ in range(n+1):
        free = [i for i in range(n) if i not in fixed]
        residual = [goal[k]-sum(a[i][k]*v for i,v in fixed.items())
                    -sum(a[i][k]*priors[i] for i in free) for k in range(3)]
        matrix = [[sum(areas[i]*a[i][j]*a[i][k] for i in free)
                   for k in range(3)] for j in range(3)]
        lam = solve3(matrix, residual)
        if lam is None:
            return None
        w = [fixed.get(i, priors[i]+areas[i]*sum(a[i][k]*lam[k] for k in range(3)))
             for i in range(n)]
        bad = [i for i in free if w[i] < -1e-10 or w[i] > caps[i]+1e-10]
        if not bad:
            return [min(caps[i], max(0.,v)) for i,v in enumerate(w)]
        worst = max(bad, key=lambda i:max(-w[i], w[i]-caps[i]))
        fixed[worst] = 0. if w[worst] < 0 else caps[worst]
    return None


def contact_with_weights(contact, weights, weight):
    c = deepcopy(contact)
    c["normal_N"] = {p["id"]:float(w)*weight for p,w in zip(c["patches"],weights)}
    c["total_normal_N"] = sum(c["normal_N"].values())
    c["by_foot_N"] = {s:sum(c["normal_N"][p["id"]] for p in c["patches"] if p["side"]==s)
                      for s in ("L", "R")}
    c["pressure_kpa"] = {p["id"]:c["normal_N"][p["id"]]/p["area_m2"]/1000.
                         for p in c["patches"]}
    return c


class AllocatingContact(ContactModel):
    def __init__(self, design):
        super().__init__(design)
        self.prior = None

    def solve(self, feet, active_sides, desired_cop, normal_N, inactive=None):
        native = super().solve(feet, active_sides, desired_cop, normal_N, inactive)
        if self.prior is None or not native["feasible"] or set(active_sides)!={"L", "R"}:
            return native
        patches = native["patches"]
        if set(self.prior)!={p["id"] for p in patches}:
            return native
        priors = [self.prior[p["id"]] for p in patches]
        if not all(type(v) in (float,int) and math.isfinite(v) and 0<=v<=1 for v in priors):
            raise ValueError("invalid allocation prior")
        caps = [min(1.,p["area_m2"]*CONFIG["pressure_kpa"]*1000./normal_N) for p in patches]
        weights = constrained_weights(patches, caps, native["cop_m"], priors)
        if weights is None:
            return native
        candidate = contact_with_weights(native, weights, normal_N)
        force_error = abs(candidate["total_normal_N"]-normal_N)
        moment_error = max(abs(sum(candidate["normal_N"][p["id"]]*p["xy"][k] for p in patches)
                               -normal_N*native["cop_m"][k]) for k in range(2))
        if (force_error>1e-7 or moment_error>1e-7 or
            min(candidate["by_foot_N"].values())/normal_N<CONFIG["minimum_foot_share"]-1e-9 or
            max(candidate["pressure_kpa"].values())>CONFIG["pressure_kpa"]+1e-7):
            return native
        candidate["load_allocation"] = dict(native_normal_N=deepcopy(native["normal_N"]),
            native_cop_m=list(native["cop_m"]), force_error_N=force_error,
            moment_error_Nm=moment_error, prior=deepcopy(self.prior))
        return candidate


class LoadAwareLoop(PostureLoop):
    """A pressure adapter; choosing an allocation remains an explicit operation."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.contact = AllocatingContact(self.design)
        self.allocation = None
        self.preview_record = None

    def _prepare(self, env, dt):
        self.contact.prior = None
        super()._prepare(env, dt)
        if (self.state.swing is None and not self.state.reflex_recovery and
            self.state.phase!="failed" and set(self._active())=={"L", "R"}):
            self.contact.prior = self.allocation

    def _preview(self, contact, cop, desired_cmp, proposed_feet, dt, env):
        self.preview_record = dict(state=asdict(self.state), contact=deepcopy(contact),
            cop=list(cop), desired_cmp=list(desired_cmp), proposed_feet=deepcopy(proposed_feet),
            dt=dt, env=deepcopy(env))
        return super()._preview(contact, cop, desired_cmp, proposed_feet, dt, env)

    def step(self, env):
        self.preview_record = None
        try:
            return super().step(env)
        finally:
            # Observation and the next native preparatory decision see native statics.
            self.contact.prior = None


def nominal_environment(env):
    return replace(deepcopy(env), external_impulse_N_s=[0.,0.], prescribed_slip_m={})


def prediction(loop, env, allocation=None):
    shadow = deepcopy(loop)
    shadow.allocation = deepcopy(allocation)
    frame = shadow.step(nominal_environment(env))
    return shadow, frame


def frame_digest(frame):
    return cb.ab.sha256(frame)


def frame_summary(frame):
    return dict(valid=cb.frame_valid(frame), support_fraction=frame["contact"]["joint_support_fraction"],
                phase=frame["posture"]["phase"], failure=frame["posture"]["failed_reason"],
                frame_sha256=frame_digest(frame))


def optimize_allocation(shadow, frame):
    """Minimize worst guarded joint utilization at the exact native global CoP."""
    rec = shadow.preview_record
    if rec is None:
        return None, dict(status="missing_preview")
    state, contact = rec["state"], rec["contact"]
    if (state["swing"] is not None or state["reflex_recovery"] or
        state["phase"]=="failed" or not contact["feasible"] or
        {p["side"] for p in contact["patches"]}!={"L", "R"}):
        return None, dict(status="outside_double_support_scope")
    motor = frame["motor"]
    cap = np.asarray([motor["capacity_N"][c]*motor["hazard_fraction_cap"][c] for c in JOINTS])
    if min(cap)<=0 or motor["critical_stop"] or motor["systemic_stop"]:
        return None, dict(status="guarded_joint_unavailable", guarded_capacity_N=dict(zip(JOINTS,cap.tolist())))
    # The preview is evaluated from the actual prepared pre-integration state.
    model = deepcopy(shadow)
    model.state = PostureState(**deepcopy(state))
    patches = contact["patches"]
    weight = model.weight
    w0 = np.asarray([contact["normal_N"][p["id"]]/weight for p in patches])
    caps = np.asarray([min(1.,p["area_m2"]*CONFIG["pressure_kpa"]*1000./weight) for p in patches])
    matrix = np.asarray([[1.]*len(patches),*[ [p["xy"][k] for p in patches] for k in range(2)]])
    goal = np.asarray([1.,*contact["cop_m"]])
    sides = np.asarray([[float(p["side"]==s) for p in patches] for s in ("L","R")])

    def demand(w):
        c = contact_with_weights(contact, w, weight)
        preview = PostureLoop._preview(model, c, rec["cop"], rec["desired_cmp"],
                                        rec["proposed_feet"], rec["dt"], rec["env"])
        return np.asarray([preview[3][channel] for channel in JOINTS])

    original = np.asarray([motor["postural_requests_N"][c] for c in JOINTS])
    cb.require(float(np.max(np.abs(demand(w0)-original)))<1e-7,
               "allocation preview does not reproduce native joint requests")
    x0 = np.r_[w0, max(demand(w0)/cap)]
    solution = minimize(lambda x:x[-1], x0, method="SLSQP",
        bounds=[(0.,float(v)) for v in caps]+[(0.,100.)],
        constraints=[dict(type="eq",fun=lambda x:matrix@x[:-1]-goal),
                     dict(type="ineq",fun=lambda x:x[-1]-demand(x[:-1])/cap),
                     dict(type="ineq",fun=lambda x:sides@x[:-1]-CONFIG["minimum_foot_share"])],
        options=dict(ftol=CONFIG["solver_ftol"],maxiter=CONFIG["max_iterations"]))
    w = solution.x[:-1]
    finite = bool(np.all(np.isfinite(solution.x)))
    info = dict(status="optimizer_candidate" if solution.success else "optimizer_not_converged",
                converged=bool(solution.success), iterations=int(solution.nit),
                message=str(solution.message), finite=finite)
    if not finite:
        return None, info
    error = float(np.max(np.abs(matrix@w-goal)))
    ratio = float(max(demand(w)/cap))
    info.update(equality_error=error, max_guarded_utilization=ratio,
                minimum_foot_share=float(min(sides@w)),
                guarded_capacity_N=dict(zip(JOINTS, cap.tolist())))
    admissible = (solution.success and error<1e-9 and min(w)>=-1e-10 and
                  min(caps-w)>=-1e-10 and min(sides@w)>=CONFIG["minimum_foot_share"]-1e-9
                  and ratio<=1./CONFIG["support_fraction"]+1e-9)
    if not admissible:
        info["status"] = "no_admissible_optimizer_candidate"
        return None, info
    prior = {p["id"]:float(max(0.,min(v,c))) for p,v,c in zip(patches,w,caps)}
    return prior, info


class LoadController:
    def __init__(self, *, allocation_enabled=True):
        self.reactive = cb.CerebellarSupervisor(False)
        self.allocation_enabled = allocation_enabled

    def choose(self, loop, env):
        chosen, reactive = self.reactive.choose(loop, env)
        if chosen is None:
            return None, None, dict(reason="terminal_mechanical_failure", reactive=reactive)
        shadow, baseline = prediction(loop, chosen)
        evidence = dict(reactive=reactive, native_forecast=frame_summary(baseline), optimizations=[])
        if cb.frame_valid(baseline):
            return chosen, None, dict(reason="native_valid", **evidence)
        # A new allocation is considered before vetoing the requested movement.
        candidates = [chosen]
        if chosen.command!="stand" and loop.state.swing is None and not loop.state.reflex_recovery:
            candidates.append(replace(chosen, command="stand"))
        for index,candidate in enumerate(candidates):
            if index:
                shadow, baseline = prediction(loop, candidate)
                if cb.frame_valid(baseline):
                    self.reactive.hold=True; self.reactive.safe_ticks=0
                    return candidate, None, dict(reason="native_stand_valid", selected_forecast=frame_summary(baseline), **evidence)
            if not self.allocation_enabled:
                continue
            prior, optimization = optimize_allocation(shadow, baseline)
            recorded = dict(command=candidate.command, **optimization)
            evidence["optimizations"].append(recorded)
            if prior is not None:
                _, validated = prediction(loop, candidate, prior)
                recorded["executed_forecast"] = frame_summary(validated)
                if cb.frame_valid(validated):
                    if candidate.command=="stand":
                        self.reactive.hold=True; self.reactive.safe_ticks=0
                    return candidate, prior, dict(reason="pressure_redistributed", selected_forecast=frame_summary(validated), **evidence)
        # Advance the real simulator once with its original protections; do not
        # turn an infeasible prediction into a fictitious frozen-time recovery.
        return chosen, None, dict(reason="no_admissible_candidate", **evidence)

    def checkpoint(self):
        payload = dict(schema=SCHEMA, source_sha256=fingerprint(), config=deepcopy(CONFIG),
                       dependencies=dependency_identity(),
                       allocation_enabled=self.allocation_enabled,
                       hold=self.reactive.hold, safe_ticks=self.reactive.safe_ticks)
        return dict(payload=payload, sha256=cb.ab.sha256(payload))

    @classmethod
    def restore(cls, checkpoint):
        p = deepcopy(checkpoint["payload"])
        cb.require(checkpoint["sha256"]==cb.ab.sha256(p) and p["schema"]==SCHEMA and
                   p["source_sha256"]==fingerprint() and p["config"]==CONFIG and
                   p["dependencies"]==dependency_identity(),
                   "controller checkpoint identity mismatch")
        cb.require(type(p["allocation_enabled"]) is bool and type(p["hold"]) is bool and
                   type(p["safe_ticks"]) is int and p["safe_ticks"]>=0, "invalid controller state")
        obj=cls(allocation_enabled=p["allocation_enabled"])
        obj.reactive.hold=p["hold"]; obj.reactive.safe_ticks=p["safe_ticks"]
        return obj


def session_checkpoint(loop, controller, completed_ticks):
    """Save a matched pair after a completed tick; no in-flight action replay."""
    cb.require(type(completed_ticks) is int and completed_ticks>=0,"invalid completed tick count")
    payload=dict(schema="nasuraya-load-session/0.2",body=loop.checkpoint(),
                 controller=controller.checkpoint(),scope="completed_tick_boundary",
                 completed_ticks=completed_ticks,body_time_s=loop.state.time_s)
    return dict(payload=payload,sha256=cb.ab.sha256(payload))


def restore_session(checkpoint):
    """Validate the entire saved envelope before restoring its paired records."""
    try:
        cb.require(set(checkpoint)=={"payload","sha256"},"invalid session envelope")
        payload=deepcopy(checkpoint["payload"])
        cb.require(checkpoint["sha256"]==cb.ab.sha256(payload),"session checksum mismatch")
        cb.require(set(payload)=={"schema","body","controller","scope","completed_ticks","body_time_s"}
                   and payload["schema"]=="nasuraya-load-session/0.2"
                   and payload["scope"]=="completed_tick_boundary","session identity mismatch")
        cb.require(type(payload["completed_ticks"]) is int and payload["completed_ticks"]>=0,
                   "invalid completed tick count")
        loop=LoadAwareLoop.restore(payload["body"])
        controller=LoadController.restore(payload["controller"])
        cb.require(type(payload["body_time_s"]) in (float,int) and math.isfinite(payload["body_time_s"])
                   and payload["body_time_s"]==loop.state.time_s,"session/body clock mismatch")
        return loop,controller,payload["completed_ticks"]
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError("malformed load session checkpoint") from exc
