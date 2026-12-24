"""Local fixtures only. No external processes or access to the host's systemd."""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import arcane_resume as a


class Host:
    def __init__(self, base):
        self.home = base
        self.practice = base / "arcane-v1/practice/latest.json"
        self.report = base / "unity-core-v1/coordination.json"
        self.history = base / "unity-core-v1/arcane-memory-v1/history.sqlite3"
        self.system = base / "system"
        for path in (self.system, self.practice.parent, self.history.parent):
            path.mkdir(parents=True)
        self.code = self.report.with_name("coordinator.py")
        self.code.write_text("# arcane_learning_v1")
        self.units = {s: dict(LoadState="loaded", Type="oneshot", User="fixture",
                         RemainAfterExit="no", ActiveState="inactive",
                         ExecMainStartTimestampMonotonic="100", OnSuccess="",
                         Result="success", ExecMainStatus="0") for s in a.SERVICES}
        self.units["ollama.service"] = dict(ActiveState="active")
        self.units[a.UNITY]["ExecStartPost"] = "arcane-save.py"
        for s, d in a.EDGES:
            self.units[s]["OnSuccess"] = d
        for t, s in zip(a.TIMERS, a.SERVICES):
            self.units[t] = dict(Unit=s, UnitFileState="enabled", LoadState="loaded",
                                 ActiveState="active", SubState="waiting")
        self.fault = ""
        self.started = []
        self.produce("previous")

    def produce(self, title):
        trials = ["example", "counterexample", "decision"]
        if self.fault == "duplicate":
            trials[2] = trials[0]
        if self.fault == "partial":
            trials.pop()
        raw = json.dumps(dict(lesson=title, trials=trials, mode="textual-simulation",
                              status="provisional")).encode()
        key = a.digest(raw)
        self.practice.write_bytes(raw)
        if self.fault != "old-report":
            meta = dict(sha=key if self.fault != "wrong" else "0"*64, trials=3)
            self.report.write_text(json.dumps(dict(context=dict(arcane_learning_v1=meta),
                                     recommendation="" if self.fault == "empty" else "review")))
        with closing(sqlite3.connect(self.history)) as db, db:
            db.execute("create table if not exists history(sha text primary key, source blob)")
            if self.fault != "lost":
                db.execute("insert or replace into history values(?,?)",
                           (key, b"changed" if self.fault == "changed" else raw))

    def ctl(self, cmd, *args):
        if cmd == "daemon-reload":
            for src, dst in a.EDGES:
                path = self.system/(src+".d")/"98-arcane-resume.conf"
                if path.exists() and dst in path.read_text():
                    self.units[src]["OnSuccess"] = dst
            return ""
        name = args[-1]
        unit = self.units[name]
        if cmd == "show":
            return "\n".join(k+"="+unit[k] for k in args[1].split(",") if k in unit)
        if cmd == "list-timers":
            return "Fri 2026-12-25 01:00:00 UTC 10h left " + name
        if cmd in ("enable", "disable"):
            unit["UnitFileState"] = cmd + "d"
        elif cmd in ("start", "stop") and name in a.TIMERS:
            if cmd == "start" and self.fault == "timer" and name == a.TIMERS[1]:
                raise a.Stop("timer")
            unit["ActiveState"] = "active" if cmd == "start" else "inactive"
        elif cmd == "start" and name == a.FETCH:
            self.started.append(name)
            unit.update(ExecMainStartTimestampMonotonic="150", ActiveState="inactive", Result="success")
        elif cmd == "start" and name == a.LEARN:
            self.started.append(name)
            for i, s in enumerate((a.LEARN, a.UNITY, a.REVIEW)):
                self.units[s]["ExecMainStartTimestampMonotonic"] = str(200+i)
                if self.fault == s:
                    self.units[s].update(ActiveState="failed", Result="exit-code")
                    return ""
            if self.fault != "stale":
                self.produce("previous" if self.fault == "same" else "next lesson")
        else:
            raise AssertionError((cmd, args))
        return ""


class TestResume(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.host = h = Host(Path(td.name).resolve())
        for mock in (patch.object(a, "BASE", h.home), patch.object(a, "SYSTEM", h.system),
                     patch.object(a, "ctl", h.ctl), patch.object(a, "secure_dir")):
            mock.start()
            self.addCleanup(mock.stop)
        self.log = io.StringIO()

    def run_host(self, fail=False):
        with redirect_stdout(self.log):
            if fail:
                with self.assertRaises(a.Stop):
                    a.resume()
            else:
                a.resume()
        self.assertEqual("ARCANE_ACTIVE" in self.log.getvalue(), not fail)

    def test_existing_chain(self):
        self.run_host()
        self.assertIn("CHANGED_LESSON", self.log.getvalue())
        self.assertEqual(self.host.started, [a.LEARN])
        self.assertEqual(list(self.host.system.iterdir()), [])

    def test_repeat_is_labeled(self):
        self.host.fault = "same"
        self.run_host()
        self.assertIn("REPEATED_LESSON", self.log.getvalue())

    def test_failed_downloader_retried_once(self):
        self.host.units[a.FETCH].update(ActiveState="failed", Result="exit-code")
        self.run_host()
        self.assertEqual(self.host.started, [a.FETCH, a.LEARN])

    def test_missing_hook_or_disabled_model(self):
        for s, key, val in ((a.UNITY, "ExecStartPost", ""), ("ollama.service", "ActiveState", "inactive"),
                            (a.TIMERS[0], "UnitFileState", "masked")):
            with self.subTest(unit=s), patch.dict(self.host.units[s], {key:val}):
                self.run_host(True)
        self.assertFalse(self.host.started)

    def test_stalled_timer(self):
        with patch.object(a.time, "monotonic", side_effect=[0,1,2,3,4,5,6,67]):
            self.host.units[a.TIMERS[0]]["SubState"] = "elapsed"
            self.run_host(True)
        self.assertNotIn("NEXT", self.log.getvalue())

    def test_missing_edges_and_disabled_timers(self):
        for s, _ in a.EDGES:
            self.host.units[s]["OnSuccess"] = ""
        for t in a.TIMERS:
            self.host.units[t].update(ActiveState="inactive", UnitFileState="disabled")
        self.run_host()
        self.assertEqual(len(list(self.host.system.rglob("*.conf"))), 2)
        self.assertEqual(self.log.getvalue().count("NEXT "), 3)

    def test_busy_or_unexpected_units(self):
        for key, value in (("ActiveState", "activating"), ("User", "root"),
                           ("LoadState", "masked"), ("OnSuccess", a.LEARN)):
            with self.subTest(key=key), patch.dict(self.host.units[a.LEARN], {key:value}):
                self.run_host(True)
        self.assertFalse(self.host.started)

    def test_failed_phase(self):
        for s in (a.LEARN, a.UNITY, a.REVIEW):
            with self.subTest(phase=s):
                for v in a.SERVICES:
                    self.host.units[v].update(ActiveState="inactive", Result="success",
                                              ExecMainStartTimestampMonotonic="100")
                self.host.fault = s
                self.run_host(True)

    def test_timer_failure_restores_changes(self):
        self.host.fault = "timer"
        for src, _ in a.EDGES:
            self.host.units[src]["OnSuccess"] = ""
        for t in a.TIMERS:
            self.host.units[t].update(ActiveState="inactive", UnitFileState="disabled")
        self.run_host(True)
        self.assertFalse(list(self.host.system.iterdir()))
        for t in a.TIMERS:
            self.assertEqual(self.host.units[t]["ActiveState"], "inactive")
            self.assertEqual(self.host.units[t]["UnitFileState"], "disabled")

    def test_conflicting_config_is_preserved(self):
        folder = self.host.system/(a.LEARN + ".d")
        folder.mkdir()
        target = folder/"98-arcane-resume.conf"
        target.write_text("# local override")
        self.host.units[a.LEARN]["OnSuccess"] = ""
        with self.assertRaises(FileExistsError):
            a.resume()
        self.assertEqual(target.read_text(), "# local override")
        self.assertFalse(self.host.started)


def reject(fault):
    def test(self):
        self.host.fault = fault
        self.run_host(True)
    return test


for fault in ("duplicate", "partial", "wrong", "lost", "changed", "stale", "old-report", "empty"):
    setattr(TestResume, "test_reject_" + fault.replace("-", "_"), reject(fault))


if __name__ == "__main__":
    unittest.main()
