#!/usr/bin/env python3
"""Conditional, explicit, single Ollama service restart and pinned pilot resume."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import tempfile
import time
import types
import urllib.request

sys.dont_write_bytecode = True
MAIN_PID, OLD_PID = 107368, 645589
REPORT = "/root/nasuraya-experiments/emotion-pilot-20261208T192639Z-f1d0bd41/results/20261208T192648Z-280468/report.json"
RESUME_URL = "https://raw.githubusercontent.com/zurvanproject/zohraya/a1f8235b9c02eab10f9e067649ad62ebe5d0afed/examples/nasuraya_emotion_pilot_v01/qwen_resume.py"
RESUME_SHA = "c4d304f2750e25fd9a394ed6bc8819a7efb4d7563709e893f9bd38c6d7d39efe"
PROPERTIES = ("LoadState", "ActiveState", "SubState", "MainPID", "KillMode", "SendSIGKILL", "KillSignal", "RestartKillSignal", "FinalKillSignal", "ControlGroup")


def emit(label, value):
    print(label + "=" + json.dumps(value, separators=(",", ":"), ensure_ascii=True), flush=True)


def read(path, limit=65536):
    with open(path, "rb") as handle:
        value = handle.read(limit + 1)
    if len(value) > limit:
        raise ValueError("read_limit")
    return value.decode("utf-8", errors="strict")


def command(argv, timeout=5, limit=262144):
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    data, deadline = bytearray(), time.monotonic() + min(timeout, 5)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    return "timeout", b""
                block = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
                if len(data) > limit:
                    return "output_limit", b""
        process.wait(timeout=max(0.01, deadline - time.monotonic()))
        return ("ok", bytes(data)) if process.returncode == 0 else ("nonzero_exit", b"")
    except subprocess.TimeoutExpired:
        return "timeout", b""
    finally:
        # Bound only our command/HTTP helper; never signal a server PID directly.
        if process.poll() is None:
            process.kill()
        process.wait(); process.stdout.close()


def unit(timeout=5):
    status, data = command(["/usr/bin/systemctl", "show", "ollama.service", "--no-pager", "--property=" + ",".join(PROPERTIES)], timeout)
    if status != "ok":
        raise ValueError("unit_unavailable")
    return dict(line.split("=", 1) for line in data.decode().splitlines() if "=" in line)


def valid_group(value):
    return bool(value and value.startswith("/") and all(re.fullmatch(r"[A-Za-z0-9_.@:-]+", x) and x not in {".", ".."} for x in value[1:].split("/")))


def under(value, parent):
    return valid_group(value) and valid_group(parent) and (value == parent or value.startswith(parent + "/"))


def proc(pid):
    base = Path("/proc") / str(int(pid))
    fields = read(base / "stat", 4096).rsplit(")", 1)[1].split()
    groups = [line.split(":", 2)[2] for line in read(base / "cgroup", 8192).splitlines() if line.startswith("0::")]
    if len(groups) != 1 or not valid_group(groups[0]):
        raise ValueError("cgroup_unverified")
    ticks = os.sysconf("SC_CLK_TCK")
    return {"pid": int(pid), "comm": read(base / "comm", 80).strip(), "ppid": int(fields[1]),
            "start_ticks": int(fields[19]), "age_s": float(read("/proc/uptime", 100).split()[0]) - int(fields[19]) / ticks,
            "cgroup": groups[0], "exe_base": Path(os.readlink(base / "exe")).name}


def process_start_ticks(pid):
    return int(read(Path("/proc") / str(pid) / "stat", 4096).rsplit(")", 1)[1].split()[19])


def listeners(main_pid):
    sockets = set()
    with os.scandir(Path("/proc") / str(main_pid) / "fd") as entries:
        for n, entry in enumerate(entries):
            if n >= 4096:
                raise ValueError("fd_limit")
            try:
                target = os.readlink(entry.path)
            except FileNotFoundError:
                continue
            match = re.fullmatch(r"socket:\[([0-9]+)\]", target)
            if match:
                sockets.add(match.group(1))
    inodes, established, pending = set(), 0, 0
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in read(path, 1048576).splitlines()[1:]:
            fields = line.split()
            if len(fields) < 10:
                raise ValueError("socket_table_unverified")
            if int(fields[1].rsplit(":", 1)[1], 16) != 11434:
                continue
            if fields[3] == "0A":
                inodes.add(fields[9])
            elif fields[3] == "01":
                established += 1
            elif fields[3] not in {"06", "07"}:
                pending += 1
    return {"owned": bool(inodes) and inodes <= sockets, "count": len(inodes), "established": established, "pending": pending}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("redirect_rejected")


def api_worker(route):
    if route not in {"/api/ps", "/api/version"}:
        return {"ok": False}
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open("http://127.0.0.1:11434" + route, timeout=3) as response:
            data = response.read(65537)
        if len(data) > 65536:
            raise ValueError("response_limit")
        result = json.loads(data)
        if route == "/api/ps" and isinstance(result.get("models"), list):
            return {"ok": True, "count": len(result["models"])}
        if route == "/api/version" and isinstance(result.get("version"), str) and re.fullmatch(r"[0-9A-Za-z_.+-]{1,80}", result["version"]):
            return {"ok": True, "version": result["version"]}
    except Exception:
        pass
    return {"ok": False}


def api(route, timeout=4):
    status, data = command([sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--local-api", route], timeout, 1024)
    return json.loads(data) if status == "ok" else {"ok": False}


def inspect():
    result = {"unit": {}, "main": {}, "old": {}, "listeners": {}, "loaded": {}, "fresh_runners": [], "work_units": [], "errors": []}
    try:
        result["unit"] = unit()
        result["main"] = proc(int(result["unit"].get("MainPID", 0)))
        result["old"] = proc(OLD_PID)
        result["loaded"] = api("/api/ps")
        group = result["unit"].get("ControlGroup", "")
        with os.scandir("/proc") as entries:
            count = 0
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                count += 1
                if count > 4096:
                    raise ValueError("process_limit")
                try:
                    if read(Path(entry.path) / "comm", 80).strip() in {"llama-server", "ollama_llama_se", "ollama_llama_server"}:
                        child = proc(int(entry.name))
                        if under(child["cgroup"], group) and child["age_s"] < 300:
                            result["fresh_runners"].append(child["pid"])
                except (FileNotFoundError, ProcessLookupError):
                    continue
        status, data = command(["/usr/bin/systemctl", "list-units", "--type=service", "--state=active,activating,reloading,deactivating", "--plain", "--no-legend", "--no-pager"])
        if status != "ok":
            raise ValueError("work_units_unverified")
        for line in data.decode().splitlines():
            fields = line.split()
            if len(fields) >= 4 and re.fullmatch(r"[A-Za-z0-9_.@:-]{1,120}\.service", fields[0]) and re.search(r"cognition|qwen|inference", fields[0], re.I) and fields[3] not in {"dead", "exited", "failed"}:
                result["work_units"].append(fields[0])
        # Last read before returning: do not rely on an earlier idle snapshot.
        result["listeners"] = listeners(result["main"]["pid"])
    except Exception:
        result["errors"].append("ownership_or_idle_state_unavailable")
    return result


def check_errors(snapshot):
    errors = list(snapshot.get("errors", [])); u, main, old = (snapshot.get(k, {}) for k in ("unit", "main", "old"))
    tests = {
        "unit_not_active_running": u.get("LoadState") == "loaded" and u.get("ActiveState") == "active" and u.get("SubState") == "running",
        "main_identity_changed": str(u.get("MainPID")) == str(MAIN_PID) and main.get("pid") == MAIN_PID and main.get("comm") == "ollama" and main.get("exe_base") == "ollama",
        "stop_policy_unverified": u.get("KillMode") in {"control-group", "mixed"} and u.get("SendSIGKILL") == "yes" and u.get("KillSignal") in {"15", "SIGTERM"} and u.get("RestartKillSignal", "") in {"", "0", "15", "SIGTERM"} and u.get("FinalKillSignal") in {"9", "SIGKILL"},
        "unit_cgroup_unverified": valid_group(u.get("ControlGroup", "")) and u.get("ControlGroup", "").endswith("/ollama.service"),
        "main_outside_unit": under(main.get("cgroup", ""), u.get("ControlGroup", "")),
        "old_runner_identity_unverified": old.get("pid") == OLD_PID and old.get("comm") == "llama-server" and old.get("exe_base") == "llama-server" and old.get("ppid") == 1 and old.get("age_s", 0) > 3600,
        "old_runner_outside_unit": under(old.get("cgroup", ""), u.get("ControlGroup", "")),
        "listener_not_owned_by_main": snapshot.get("listeners", {}).get("owned") is True,
        "active_or_pending_connections": snapshot.get("listeners", {}).get("established") == 0 and snapshot.get("listeners", {}).get("pending") == 0,
        "loaded_models_or_api_unknown": snapshot.get("loaded", {}).get("ok") is True and snapshot.get("loaded", {}).get("count") == 0,
        "fresh_runner_present": snapshot.get("fresh_runners") == [],
        "possible_model_work_active": snapshot.get("work_units") == [],
    }
    return errors + [key for key, passed in tests.items() if not passed]


def identity(snapshot):
    return tuple((snapshot[k].get("pid"), snapshot[k].get("start_ticks"), snapshot[k].get("cgroup")) for k in ("main", "old"))


def summary(snapshot):
    unit_info = snapshot.get("unit", {}); main = snapshot.get("main", {}); old = snapshot.get("old", {})
    group = unit_info.get("ControlGroup", "")
    path = old.get("cgroup", ""); names = [p for p in path.split("/") if re.fullmatch(r"[A-Za-z0-9_.@:-]{1,120}\.(?:service|scope)", p)]
    safe_unit = {k: v if re.fullmatch(r"[A-Za-z0-9_-]{0,32}", v) else "unknown" for k in PROPERTIES if k not in {"ControlGroup", "MainPID"} for v in [str(unit_info.get(k, "unknown"))]}
    def safe_exe(process):
        value = process.get("exe_base", "unknown")
        return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.()+ -]{1,80}", value) else "unknown"
    return {"unit": safe_unit, "main_pid": main.get("pid"), "main_exe": safe_exe(main), "main_start_ticks": main.get("start_ticks"),
            "old_pid": old.get("pid"), "old_exe": safe_exe(old), "old_start_ticks": old.get("start_ticks"), "old_age_s": round(old.get("age_s", 0)),
            "old_group": "same_unit" if path and path == group else "child_unit" if under(path, group) else "outside_or_unknown",
            "old_unit": names[-1] if names else "unknown", "listeners": snapshot.get("listeners"),
            "loaded": snapshot.get("loaded"), "fresh_runners": snapshot.get("fresh_runners"), "work_units": snapshot.get("work_units")}


@contextmanager
def prepare_resume(report):
    with tempfile.TemporaryDirectory(prefix="nasu-verified-resume-") as folder:
        opener = urllib.request.build_opener(NoRedirect())  # Public fixed HTTPS uses the configured proxy.
        with opener.open(RESUME_URL, timeout=20) as response:
            data = response.read(100001)
        if len(data) > 100000 or hashlib.sha256(data).hexdigest() != RESUME_SHA:
            raise ValueError("resume_checksum_mismatch")
        path = Path(folder) / "qwen_resume.py"; path.write_bytes(data); path.chmod(0o600)
        module = types.ModuleType("nasu_verified_resume"); module.__file__ = str(path)
        exec(compile(data, str(path), "exec"), module.__dict__)
        module.validate_source(report)  # Pure validation before any service action.
        yield path


def wait_recovery(baseline, timeout=40):
    deadline = time.monotonic() + min(timeout, 40)
    while time.monotonic() < deadline:
        try:
            current = unit(min(5, deadline - time.monotonic()))
            pid = int(current.get("MainPID", 0))
            try:
                old_gone = process_start_ticks(OLD_PID) != baseline["old"]["start_ticks"]
            except (FileNotFoundError, ProcessLookupError):
                old_gone = True
            if pid > 0 and pid != MAIN_PID and old_gone and current.get("ActiveState") == "active" and current.get("SubState") == "running":
                main = proc(pid)
                owned = listeners(pid)
                if current.get("ControlGroup") == baseline["unit"].get("ControlGroup") and main["comm"] == "ollama" and main["exe_base"] == "ollama" and under(main["cgroup"], current.get("ControlGroup", "")) and owned.get("owned") is True and owned.get("count", 0) > 0 and api("/api/version", min(4, max(0.01, deadline - time.monotonic()))).get("ok") is True:
                    return True
        except Exception:
            pass
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    return False


def run_resume(path, report):
    return subprocess.call([sys.executable, "-I", "-S", "-B", str(path), "--report", str(report)])


def recover(args):
    baseline = inspect(); errors = check_errors(baseline); emit("PRECHECK", summary(baseline))
    if errors:
        emit("STOP", {"reasons": errors, "restart_requested": False}); return 2
    if not args.restart_once:
        emit("STATUS", {"mode": "check_only", "restart_requested": False}); return 0
    stage, restart_requested = "preparation", False
    try:
        with prepare_resume(args.report) as helper:
            fresh = inspect(); errors = check_errors(fresh)
            if identity(fresh) != identity(baseline):
                errors.append("process_identity_changed_during_preparation")
            if errors:
                emit("STOP", {"reasons": errors, "restart_requested": False}); return 2
            emit("NOTICE", {"effect": "brief_interruption_of_shared_model_service", "maximum_restarts": 1})
            print("ACTION=RESTART_OLLAMA_ONCE", flush=True)
            stage, restart_requested = "restart_request", True
            status, _ = command(["/usr/bin/systemctl", "--no-block", "restart", "ollama.service"])
            if status != "ok":
                emit("STOP", {"reason": "restart_request_not_confirmed", "no_retry": True}); return 2
            stage = "service_recovery"
            if not wait_recovery(fresh):
                emit("STOP", {"reason": "recovery_not_verified_within_40s", "restart_may_still_be_pending": True, "no_retry": True}); return 2
            emit("SERVICE", {"status": "recovered", "pilot": "starting_pinned_resume"})
            stage = "model_resume"
            code = run_resume(helper, args.report)
            emit("RECOVERY_END", {"service_recovery_verified": True, "pilot_exit": code, "no_further_restart": True})
            return code
    except Exception:
        emit("STOP", {"reason": "preparation_or_execution_failed", "stage": stage, "restart_requested": restart_requested, "no_retry": True}); return 2


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--local-api":
        print(json.dumps(api_worker(sys.argv[2]))); return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restart-once", action="store_true", help="Explicitly authorize one conditional Ollama restart")
    parser.add_argument("--report", default=REPORT)
    return recover(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
