"""Behavioral acceptance checks for the experimental pressure allocator.

Run directly after installing the experiment's pinned numerical dependencies.
All trajectories are simulated; no physical actuator or model API is used.
"""
from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"runtimes/tadash_body"), str(ROOT/"tools"), str(ROOT)]
import unified_body_v2  # Establish the verified retained runtime's nested paths.
from posture_step import PostureLoop, GaitEnvironment, Inputs
from run_balance_checks import ConservationAudit, GasAudit, PhysicsAudit
import nasuraya_cerebellum as cb
import cerebellum_load_control as lc


def pulse(tick, hazard=.60):
    return GaitEnvironment(command="walk", body=Inputs(dt_s=.05,
        stimuli={"knee_L":{"mechanical":hazard}} if 20<=tick<30 else {}))


def advance(loop, controller, env):
    chosen, prior, evidence = controller.choose(loop, env)
    if chosen is None:
        raise AssertionError("unexpected terminal request in test continuation")
    loop.allocation = prior
    frame = loop.step(chosen)
    return frame, chosen, prior, evidence


def continuation(loop, controller, start, stop):
    rows = []
    for tick in range(start, stop):
        frame, chosen, prior, evidence = advance(loop, controller, pulse(tick))
        if not cb.frame_valid(frame):
            raise AssertionError("continuation failed at tick "+str(tick))
        rows.append(dict(tick=tick, frame_sha256=lc.frame_digest(frame),
                         command=chosen.command, allocation=prior,
                         reason=evidence["reason"]))
    return dict(rows=rows, body_sha256=loop.checkpoint()["sha256"],
                controller=controller.checkpoint())


class LoadControlAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cb.ab.verify_inputs()
        warm = lc.LoadAwareLoop()
        for tick in range(20):
            warm.step(pulse(tick))
        cls.warm_checkpoint = warm.checkpoint()

    def warmed(self):
        return lc.LoadAwareLoop.restore(deepcopy(self.warm_checkpoint))

    def audited(self, loop, env):
        resources = ConservationAudit(asdict(loop.body.state))
        gases, physics = GasAudit(loop), PhysicsAudit(loop)
        frame = loop.step(env)
        resources.frame(frame); gases.frame(frame); physics.frame(frame, env)
        self.assertTrue(all(a.result()["passed"] for a in (resources, gases, physics)))
        return frame

    def test_zero_allocation_preserves_complete_native_trajectories(self):
        """The dormant adapter is exactly neutral, including native failure."""
        cases = (("walk",240), ("slip",280), ("pain",60))
        for name, ticks in cases:
            with self.subTest(scenario=name):
                native, adapted = PostureLoop(), lc.LoadAwareLoop()
                resources = ConservationAudit(asdict(adapted.body.state))
                gases, physics = GasAudit(adapted), PhysicsAudit(adapted)
                executed = 0
                for tick in range(ticks):
                    env = cb.environment(name,tick)
                    expected, observed = native.step(env), adapted.step(env)
                    self.assertEqual(expected, observed)
                    self.assertEqual(native.checkpoint(), adapted.checkpoint())
                    resources.frame(observed); gases.frame(observed); physics.frame(observed,env)
                    executed += 1
                    if not cb.frame_valid(observed):
                        break
                self.assertEqual(executed,21 if name=="pain" else ticks)
                self.assertTrue(all(a.result()["passed"] for a in (resources,gases,physics)))
                if name=="walk":
                    self.assertEqual(adapted.state.walk_steps,2)

    def test_search_does_not_mutate_the_live_body(self):
        loop, controller = self.warmed(), lc.LoadController()
        before = deepcopy(loop.checkpoint())
        body_before = deepcopy(asdict(loop.body.state))
        env = pulse(20)
        env_before = deepcopy(env)
        _, prior, evidence = controller.choose(loop,env)
        self.assertIsNotNone(prior)
        self.assertEqual(evidence["reason"],"pressure_redistributed")
        self.assertEqual(loop.checkpoint(),before)
        self.assertEqual(asdict(loop.body.state),body_before)
        self.assertIsNone(loop.allocation)
        self.assertIsNone(loop.contact.prior)
        self.assertEqual(env,env_before)

    def test_hidden_impulse_and_slip_do_not_leak_into_decision(self):
        env = pulse(20)
        variants = (env, replace(env, external_impulse_N_s=[10.,0.]),
                    replace(env,prescribed_slip_m={"L":[.02,0.]}))
        decisions = []
        for variant in variants:
            chosen, prior, evidence = lc.LoadController().choose(self.warmed(),variant)
            # The outcome disturbance remains present in the real selected input.
            self.assertEqual(chosen,replace(variant,command=chosen.command))
            decisions.append((chosen.command,prior,evidence))
        self.assertEqual(decisions[0],decisions[1])
        self.assertEqual(decisions[0],decisions[2])

    def test_selected_forecast_equals_the_actual_native_tick(self):
        loop, controller = self.warmed(), lc.LoadController()
        env = pulse(20)
        chosen, prior, evidence = controller.choose(loop,env)
        self.assertIsNotNone(prior)
        _, forecast = lc.prediction(loop,chosen,prior)
        loop.allocation = prior
        actual = self.audited(loop,chosen)
        self.assertEqual(actual,forecast)
        self.assertEqual(lc.frame_digest(actual),evidence["selected_forecast"]["frame_sha256"])
        self.assertTrue(cb.frame_valid(actual))

    def test_redistribution_preserves_global_statics_and_joint_guards(self):
        loop, controller = self.warmed(), lc.LoadController()
        env = pulse(20)
        _, baseline = lc.prediction(loop,env)
        self.assertFalse(cb.frame_valid(baseline))
        chosen, prior, _ = controller.choose(loop,env)
        self.assertIsNotNone(prior)
        loop.allocation = prior
        frame = self.audited(loop,chosen)
        c, motor = frame["contact"],frame["motor"]
        self.assertTrue(cb.frame_valid(frame))
        self.assertEqual(c["patches"],baseline["contact"]["patches"])
        self.assertEqual(c["cop_m"],baseline["contact"]["cop_m"])
        self.assertEqual(frame["posture"]["tail_torque_actual_Nm"],
                         baseline["posture"]["tail_torque_actual_Nm"])
        self.assertLess(abs(sum(c["normal_N"].values())-loop.weight),1e-7)
        for k in range(2):
            moment = sum(c["normal_N"][p["id"]]*p["xy"][k] for p in c["patches"])
            self.assertLess(abs(moment-loop.weight*c["cop_m"][k]),1e-7)
        self.assertGreaterEqual(min(c["normal_N"].values()),0.)
        self.assertLessEqual(max(c["pressure_kpa"].values()),lc.CONFIG["pressure_kpa"]+1e-7)
        self.assertGreaterEqual(min(c["by_foot_N"].values())/loop.weight,.05-1e-9)
        self.assertGreaterEqual(c["joint_support_fraction"],.999)
        self.assertLess(motor["postural_requests_N"]["ankle_L"],
                        baseline["motor"]["postural_requests_N"]["ankle_L"])
        for channel in lc.JOINTS:
            available = motor["capacity_N"][channel]*motor["hazard_fraction_cap"][channel]
            self.assertLessEqual(motor["postural_force_N"][channel],available+1e-8)

    def test_allocation_is_ignored_during_swing_and_protective_reflex(self):
        _, prior, _ = lc.LoadController().choose(self.warmed(),pulse(20))
        self.assertIsNotNone(prior)
        checkpoints = []
        moving = PostureLoop()
        for tick in range(240):
            moving.step(cb.environment("walk",tick))
            if moving.state.swing is not None:
                checkpoints.append(("swing",moving.checkpoint(),cb.environment("walk",tick+1)))
                break
        slipping = PostureLoop()
        for tick in range(280):
            slipping.step(cb.environment("slip",tick))
            if slipping.state.reflex_recovery and slipping.state.swing is None:
                checkpoints.append(("reflex_settle",slipping.checkpoint(),cb.environment("slip",tick+1)))
                break
        self.assertEqual(len(checkpoints),2)
        for name,checkpoint,env in checkpoints:
            with self.subTest(phase=name):
                native = PostureLoop.restore(checkpoint)
                adapted = lc.LoadAwareLoop.restore(checkpoint)
                adapted.allocation = deepcopy(prior)
                observed = adapted.step(env)
                self.assertEqual(observed,native.step(env))
                self.assertNotIn("load_allocation",observed["contact"])
                self.assertEqual(native.checkpoint(),adapted.checkpoint())

    def test_severe_pain_is_a_real_failure_followed_by_terminal_refusal(self):
        loop, controller = self.warmed(),lc.LoadController()
        env = pulse(20,.85)
        before = asdict(loop.state)
        chosen, prior, evidence = controller.choose(loop,env)
        self.assertIsNone(prior)
        self.assertEqual(evidence["reason"],"no_admissible_candidate")
        loop.allocation = prior
        frame = self.audited(loop,chosen)
        self.assertFalse(cb.frame_valid(frame))
        self.assertEqual(frame["posture"]["failed_reason"],"insufficient_joint_or_energy_support")
        self.assertAlmostEqual(frame["posture"]["time_s"],1.05)
        for channel in ("hip_L","knee_L","ankle_L"):
            self.assertEqual(frame["motor"]["hazard_fraction_cap"][channel],0.)
            self.assertEqual(frame["motor"]["postural_force_N"][channel],0.)
            self.assertTrue(frame["state"]["latched"][channel])
        self.assertGreater(frame["state"]["fuel_J"],3_000_000.)
        self.assertEqual(frame["motor"]["priority_fractions"]["postural"],1.)
        row=cb.record_frame(20,env,chosen,frame,evidence,before)
        self.assertGreater(row["raw_capture_margin_m"],0.)
        self.assertIsNone(row["valid_capture_margin_m"])
        failed_checkpoint = loop.checkpoint()
        chosen, prior, evidence = controller.choose(loop,pulse(21,.85))
        self.assertIsNone(chosen)
        self.assertIsNone(prior)
        self.assertEqual(evidence["reason"],"terminal_mechanical_failure")
        self.assertEqual(loop.checkpoint(),failed_checkpoint)

    def test_disabled_allocator_is_a_meaningful_ablation(self):
        disabled = self.warmed()
        frame, _, prior, evidence = advance(disabled,lc.LoadController(allocation_enabled=False),pulse(20))
        self.assertIsNone(prior)
        self.assertEqual(evidence["reason"],"no_admissible_candidate")
        self.assertFalse(cb.frame_valid(frame))
        enabled = self.warmed()
        frame, _, prior, _ = advance(enabled,lc.LoadController(),pulse(20))
        self.assertIsNotNone(prior)
        self.assertTrue(cb.frame_valid(frame))

    def test_controller_checkpoint_rejects_relabelled_source_or_configuration(self):
        controller = lc.LoadController()
        saved = controller.checkpoint()
        self.assertEqual(lc.LoadController.restore(saved).checkpoint(),saved)
        for key,value in (("source_sha256","0"*64), ("config",dict(lc.CONFIG,pressure_kpa=301.)),
                          ("hold","yes")):
            with self.subTest(field=key):
                changed = deepcopy(saved)
                changed["payload"][key]=value
                changed["sha256"]=cb.ab.sha256(changed["payload"])
                with self.assertRaises(RuntimeError):
                    lc.LoadController.restore(changed)
        # A recomputed envelope hash cannot authorize a different dependency
        # implementation or numerical runtime for the saved controller state.
        for dependency in ("v01_sha256","ab_sha256","numpy","scipy"):
            with self.subTest(dependency=dependency):
                changed = deepcopy(saved)
                changed["payload"]["dependencies"][dependency] = "different-runtime"
                changed["sha256"] = cb.ab.sha256(changed["payload"])
                with self.assertRaises(RuntimeError):
                    lc.LoadController.restore(changed)

    def test_combined_session_rejects_corruption_and_mixed_body_clock(self):
        loop, controller = self.warmed(),lc.LoadController()
        saved = lc.session_checkpoint(loop,controller,20)
        restored, restored_controller, tick = lc.restore_session(json.loads(json.dumps(saved)))
        self.assertEqual(tick,20)
        self.assertEqual(restored.checkpoint(),loop.checkpoint())
        self.assertEqual(restored_controller.checkpoint(),controller.checkpoint())

        corrupted = deepcopy(saved)
        corrupted["payload"]["completed_ticks"] += 1
        with self.assertRaisesRegex(RuntimeError,"session checksum mismatch"):
            lc.restore_session(corrupted)

        broken_body = deepcopy(saved)
        broken_body["payload"]["body"]["sha256"] = "0"*64
        broken_body["sha256"] = cb.ab.sha256(broken_body["payload"])
        with self.assertRaises(ValueError):
            lc.restore_session(broken_body)

        altered_clock = deepcopy(saved)
        altered_clock["payload"]["body_time_s"] += .05
        altered_clock["sha256"] = cb.ab.sha256(altered_clock["payload"])
        with self.assertRaisesRegex(RuntimeError,"session/body clock mismatch"):
            lc.restore_session(altered_clock)

        # A newer, internally valid body must not silently replace the body
        # bound to an earlier saved boundary, even with a new envelope hash.
        frame, _, _, _ = advance(loop,controller,pulse(20))
        self.assertTrue(cb.frame_valid(frame))
        mixed = deepcopy(saved)
        mixed["payload"]["body"] = loop.checkpoint()
        mixed["sha256"] = cb.ab.sha256(mixed["payload"])
        with self.assertRaisesRegex(RuntimeError,"session/body clock mismatch"):
            lc.restore_session(mixed)

    def test_cold_process_continuation_matches_across_pulse_removal(self):
        loop, controller = self.warmed(),lc.LoadController()
        for tick in range(20,25):
            frame, _, prior, _ = advance(loop,controller,pulse(tick))
            self.assertTrue(cb.frame_valid(frame))
        self.assertIsNotNone(prior)
        request = dict(checkpoint=lc.session_checkpoint(loop,controller,25),stop=42)
        expected = continuation(loop,controller,25,42)
        completed = subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--cold-resume"],
            input=json.dumps(request),text=True,capture_output=True,check=True,timeout=60)
        actual = json.loads(completed.stdout)
        self.assertEqual(actual,expected)
        self.assertTrue(any(row["allocation"] is not None for row in actual["rows"] if row["tick"]<30))
        self.assertTrue(all(row["allocation"] is None for row in actual["rows"] if row["tick"]>=30))


if __name__=="__main__":
    if sys.argv[1:]==["--cold-resume"]:
        request = json.load(sys.stdin)
        loop, controller, start = lc.restore_session(request["checkpoint"])
        print(json.dumps(continuation(loop,controller,start,request["stop"]),allow_nan=False))
    else:
        unittest.main(verbosity=2)
