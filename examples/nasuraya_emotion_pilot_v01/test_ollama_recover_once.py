"""Critical recovery gates with FAKE ownership/API/service actions only.

No systemctl, network, model inference, or real process signaling is executed.
"""
import contextlib
import copy
import importlib.util
import io
from pathlib import Path
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("recover_under_test", HERE / "ollama_recover_once.py")
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)


def owned_idle_snapshot():
    group = "/system.slice/ollama.service"
    return {
        "unit": {"LoadState": "loaded", "ActiveState": "active", "SubState": "running",
                 "MainPID": str(recovery.MAIN_PID), "KillMode": "control-group", "SendSIGKILL": "yes",
                 "KillSignal": "15", "FinalKillSignal": "9", "ControlGroup": group},
        "main": {"pid": recovery.MAIN_PID, "comm": "ollama", "exe_base": "ollama", "ppid": 1,
                 "start_ticks": 100, "age_s": 86400, "cgroup": group},
        "old": {"pid": recovery.OLD_PID, "comm": "llama-server", "exe_base": "llama-server", "ppid": 1,
                "start_ticks": 200, "age_s": 7200, "cgroup": group},
        "listeners": {"owned": True, "count": 1, "established": 0, "pending": 0},
        "loaded": {"ok": True, "count": 0}, "fresh_runners": [], "work_units": [], "errors": [],
    }


class OneRecoveryTests(unittest.TestCase):
    def exercise(self, snapshots, restart=True, restart_status="ok", ready=True, resume_exit=0):
        args = types.SimpleNamespace(restart_once=restart, report=Path("/unit/synthetic/report.json"))
        with mock.patch.object(recovery, "inspect", side_effect=snapshots) as inspect, \
             mock.patch.object(recovery, "prepare_resume", side_effect=lambda report: contextlib.nullcontext(Path("/unit/verified_resume.py"))) as prepare, \
             mock.patch.object(recovery, "command", return_value=(restart_status, b"")) as command, \
             mock.patch.object(recovery, "wait_recovery", return_value=ready) as wait, \
             mock.patch.object(recovery, "run_resume", return_value=resume_exit) as resume, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            code = recovery.recover(args)
        return types.SimpleNamespace(code=code, inspect=inspect, prepare=prepare, command=command,
                                     wait=wait, resume=resume, output=output.getvalue())

    def test_default_mode_is_readonly(self):
        result = self.exercise([owned_idle_snapshot()], restart=False)
        self.assertEqual(result.code, 0)
        result.prepare.assert_not_called()
        result.command.assert_not_called()
        result.wait.assert_not_called()
        result.resume.assert_not_called()
        self.assertIn('"mode":"check_only"', result.output)

    def test_ownership_or_stop_policy_failures_never_mutate(self):
        mutations = (
            lambda s: s["old"].update(cgroup="/user.slice/session.scope"),
            lambda s: s["old"].update(exe_base="unrelated-program"),
            lambda s: s["main"].update(exe_base="unrelated-program"),
            lambda s: s["listeners"].update(owned=False),
            lambda s: s["unit"].update(KillMode="process"),
            lambda s: s["unit"].update(SendSIGKILL="no"),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                snapshot = owned_idle_snapshot(); mutate(snapshot)
                result = self.exercise([snapshot])
                self.assertEqual(result.code, 2)
                result.command.assert_not_called()
                result.prepare.assert_not_called()
                result.resume.assert_not_called()

    def test_busy_or_unverified_state_never_mutates(self):
        mutations = (
            lambda s: s["listeners"].update(established=1),
            lambda s: s["listeners"].update(pending=1),
            lambda s: s["loaded"].update(ok=False),
            lambda s: s["loaded"].update(count=1),
            lambda s: s.update(fresh_runners=[999]),
            lambda s: s.update(work_units=["nasuraya-cognition.service"]),
            lambda s: s.update(errors=["ownership_or_idle_state_unavailable"]),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                snapshot = owned_idle_snapshot(); mutate(snapshot)
                result = self.exercise([snapshot])
                self.assertEqual(result.code, 2)
                result.command.assert_not_called()
                result.resume.assert_not_called()

    def test_identity_change_or_new_client_between_checks_never_mutates(self):
        for key in ("main", "old", "listeners"):
            with self.subTest(changed=key):
                before = owned_idle_snapshot(); after = copy.deepcopy(before)
                if key == "listeners":
                    after[key]["established"] = 1
                else:
                    after[key]["start_ticks"] += 1
                result = self.exercise([before, after])
                self.assertEqual(result.code, 2)
                result.prepare.assert_called_once()
                result.command.assert_not_called()
                result.wait.assert_not_called()
                result.resume.assert_not_called()

    def test_success_requests_exactly_one_target_restart(self):
        before = owned_idle_snapshot()
        result = self.exercise([before, copy.deepcopy(before)])
        self.assertEqual(result.code, 0)
        result.command.assert_called_once_with(["/usr/bin/systemctl", "--no-block", "restart", "ollama.service"])
        result.wait.assert_called_once()
        result.resume.assert_called_once()
        self.assertIn('"maximum_restarts":1', result.output)

    def test_unconfirmed_or_timed_out_restart_never_retries_or_resumes(self):
        for status, ready in (("nonzero_exit", True), ("timeout", True), ("ok", False)):
            with self.subTest(status=status, ready=ready):
                before = owned_idle_snapshot()
                result = self.exercise([before, copy.deepcopy(before)], restart_status=status, ready=ready)
                self.assertEqual(result.code, 2)
                result.command.assert_called_once()
                result.resume.assert_not_called()
                if status != "ok":
                    result.wait.assert_not_called()
                self.assertIn('"no_retry":true', result.output)

    def test_failed_resumed_pilot_never_requests_second_restart(self):
        before = owned_idle_snapshot()
        result = self.exercise([before, copy.deepcopy(before)], resume_exit=2)
        self.assertEqual(result.code, 2)
        result.command.assert_called_once()
        result.resume.assert_called_once()
        self.assertIn('"no_further_restart":true', result.output)

    def test_post_restart_requires_new_listener_owner_in_same_unit(self):
        for owned, same_group, old_gone, expected in ((True, True, True, True), (False, True, True, False), (True, False, True, False), (True, True, False, False)):
            with self.subTest(owned=owned, same_group=same_group, old_gone=old_gone):
                baseline = owned_idle_snapshot()
                current = dict(baseline["unit"], MainPID="900001")
                if not same_group:
                    current["ControlGroup"] = "/changed.slice/ollama.service"
                new_main = dict(baseline["main"], pid=900001, start_ticks=900, cgroup=current["ControlGroup"])
                def fake_proc(pid):
                    if pid == recovery.OLD_PID:
                        raise FileNotFoundError("old synthetic runner is gone")
                    self.assertEqual(pid, 900001)
                    return new_main
                def fake_start_ticks(pid):
                    self.assertEqual(pid, recovery.OLD_PID)
                    if old_gone:
                        raise FileNotFoundError("old synthetic runner is gone")
                    return baseline["old"]["start_ticks"]
                clock = [0.0]
                def fake_sleep(seconds):
                    clock[0] += max(float(seconds), 0.1)
                with mock.patch.object(recovery, "unit", return_value=current), \
                     mock.patch.object(recovery, "proc", side_effect=fake_proc), \
                     mock.patch.object(recovery, "process_start_ticks", side_effect=fake_start_ticks), \
                     mock.patch.object(recovery, "listeners", return_value={"owned": owned, "count": 1, "established": 0, "pending": 0}), \
                     mock.patch.object(recovery, "api", return_value={"ok": True, "version": "unit-fake"}) as api, \
                     mock.patch.object(recovery.time, "monotonic", side_effect=lambda: clock[0]), \
                     mock.patch.object(recovery.time, "sleep", side_effect=fake_sleep):
                    ready = recovery.wait_recovery(baseline, timeout=2)
                self.assertIs(ready, expected)
                if not expected:
                    api.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
