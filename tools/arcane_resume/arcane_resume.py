"""Resume the installed Arcane -> Unity -> review chain on one Ubuntu host."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import time
from contextlib import closing

BASE = Path("/var/lib/nasuraya")
SYSTEM = Path("/etc/systemd/system")
LEARN = "nasuraya-arcane-learn.service"
FETCH = "nasuraya-arcane-download.service"
UNITY = "nasuraya-unity-coordinator.service"
REVIEW = "nasuraya-arcane-review-v1.service"
SERVICES = (FETCH, LEARN, UNITY, REVIEW)
EDGES = ((LEARN, UNITY), (UNITY, REVIEW))
TIMERS = tuple(s.removesuffix(".service") + ".timer" for s in SERVICES[:3])
LIMIT = 1_000_000


class Stop(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def say(*fields):
    print("ARCANE", *fields, flush=True)


def ctl(*args):
    p = subprocess.run(["/usr/bin/systemctl", "--no-pager", *args],
                       env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                       text=True, capture_output=True, timeout=40)
    require(p.returncode == 0, "SYSTEMCTL_" + args[0] + "_" + args[-1])
    return p.stdout.strip()


def show(unit, *keys):
    lines = ctl("show", "-p", ",".join(keys), unit).splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def prop(unit, key):
    return show(unit, key).get(key, "")


def read(path):
    require(path.resolve() == path, "UNEXPECTED_PATH")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_size <= LIMIT, "BAD_INPUT_FILE")
        data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, "INPUT_TOO_LARGE")
        return data, (s.st_dev, s.st_ino, s.st_mtime_ns, s.st_size)


def stamp(path):
    if not path.exists():
        return None
    return read(path)[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def lesson(raw):
    a = json.loads(raw)
    require(isinstance(a, dict) and a.get("mode") == "textual-simulation"
            and a.get("status") == "provisional", "UNKNOWN_PRACTICE_FORMAT")
    trials = a.get("trials")
    require(isinstance(trials, list) and len(trials) == 3 and
            all(isinstance(s, str) and s.strip() for s in [a.get("lesson"), *trials]),
            "INCOMPLETE_PRACTICE")
    require(len({" ".join(t.split()) for t in trials}) == 3, "DUPLICATE_TRIALS")
    return " ".join(a["lesson"].split())


def verify(practice, report, history, old_p, old_r, old_lesson):
    raw, ps = read(practice)
    receipt, rs = read(report)
    require(ps != old_p and rs != old_r and rs[2] >= ps[2], "STALE_RECEIPT")
    new_lesson = lesson(raw)
    key = digest(raw)
    out = json.loads(receipt)
    ctx = out.get("context", {}) if isinstance(out, dict) else {}
    meta = ctx.get("arcane_learning_v1", {}) if isinstance(ctx, dict) else {}
    require(isinstance(meta, dict) and meta.get("sha") == key and meta.get("trials") == 3
            and isinstance(out.get("recommendation"), str) and out["recommendation"].strip(),
            "NO_MATCHING_UNITY_RECOMMENDATION")
    require(history.resolve() == history and history.is_file(), "NO_HISTORY")
    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        row = db.execute("SELECT source FROM history WHERE sha=? AND length(source)<=? LIMIT 1",
                         (key, LIMIT)).fetchone()
    require(row and row[0] == raw, "HISTORY_MISMATCH")
    require(stamp(practice) == ps and stamp(report) == rs, "INPUT_CHANGED")
    return key[:12], ("FIRST_OBSERVED" if old_lesson is None else
                      "REPEATED_LESSON" if old_lesson == new_lesson else "CHANGED_LESSON")


def preflight():
    for s in SERVICES:
        info = show(s, "LoadState", "Type", "RemainAfterExit", "User", "NeedDaemonReload")
        require(info.get("LoadState") == "loaded" and info.get("Type") == "oneshot"
                and info.get("RemainAfterExit") == "no", "CHECK_UNIT " + s)
        require(info.get("NeedDaemonReload") != "yes", "PENDING_RELOAD " + s)
        if s in (LEARN, FETCH):
            require(info.get("User") not in (None, "", "root", "0"), "CHECK_USER " + s)
    for t, s in zip(TIMERS, SERVICES):
        info = show(t, "LoadState", "UnitFileState", "Unit", "Triggers")
        require(info.get("LoadState") == "loaded"
                and info.get("UnitFileState") in ("enabled", "disabled")
                and s in (info.get("Unit", "") + " " + info.get("Triggers", "")).split(),
                "CHECK_TIMER " + t)
    require(prop("ollama.service", "ActiveState") == "active", "OLLAMA_INACTIVE")
    require("arcane-save.py" in prop(UNITY, "ExecStartPost"), "HISTORY_HOOK_MISSING")
    require(b"arcane_learning_v1" in read(BASE/"unity-core-v1/coordinator.py")[0],
            "COORDINATOR_ADAPTER_MISSING")
    for s in SERVICES:
        require(prop(s, "ActiveState") in ("failed", "inactive"), "BUSY " + s)
    for index, s in enumerate(SERVICES):
        require(not set(prop(s, "OnSuccess").split()).intersection(SERVICES[:index+1]),
                "CYCLIC_HOOK " + s)


def secure_dir(directory):
    require(directory.resolve() == directory, "UNSAFE_CONFIG_PATH")
    for p in (directory, *directory.parents):
        st = p.stat()
        require(st.st_uid == 0 and not st.st_mode & 0o022, "UNSAFE_CONFIG_OWNER")


def connect(changes):
    for src, dst in EDGES:
        if dst in prop(src, "OnSuccess").split():
            continue
        folder = SYSTEM/(src + ".d")
        secure_dir(SYSTEM)
        if not folder.exists():
            folder.mkdir(mode=0o755)
            changes.append(("dir", folder))
        secure_dir(folder)
        target = folder/"98-arcane-resume.conf"
        data = ("[Unit]\nOnSuccess=" + dst + "\n").encode()
        with target.open("xb") as f:
            changes.append(("conf", (target, data)))
            f.write(data)
            os.fchmod(f.fileno(), 0o644)
            f.flush()
            os.fsync(f.fileno())
        say("LINK_ADDED", src, dst)
    if changes:
        ctl("daemon-reload")
    for src, dst in EDGES:
        require(dst in prop(src, "OnSuccess").split(), "LINK_NOT_ACTIVE " + src)


def rollback(changes):
    for kind, value in reversed(changes):
        try:
            if kind == "conf":
                path, data = value
                require(read(path)[0] == data, "CHANGED_CONFIG")
                path.unlink()
            elif kind == "dir":
                value.rmdir()
            elif kind == "enabled":
                ctl("disable", value)
            elif kind == "started":
                ctl("stop", value)
        except Exception:
            say("CHECK_ROLLBACK", kind)
    if any(k == "conf" for k, _ in changes):
        ctl("daemon-reload")
    if changes:
        say("ROLLBACK_ATTEMPTED", "lesson_data_retained")


def start_time(unit):
    return int(prop(unit, "ExecMainStartTimestampMonotonic") or "0")


def wait_done(unit, previous, deadline):
    say("WAIT", unit)
    while time.monotonic() < deadline:
        status = show(unit, "ActiveState", "ExecMainStartTimestampMonotonic",
                      "Result", "ExecMainStatus")
        started = int(status.get("ExecMainStartTimestampMonotonic") or "0")
        state = status.get("ActiveState")
        if state == "failed" and started > previous:
            raise Stop("FAILED " + unit + " " + status.get("Result", "unknown"))
        if started > previous and state == "inactive":
            require(status.get("Result") == "success" and status.get("ExecMainStatus") == "0",
                    "BAD_EXIT " + unit)
            say("EXIT_OK", unit)
            return
        time.sleep(3)
    raise Stop("NO_FRESH_EXIT " + unit)


def activate_timers(changes):
    for t in TIMERS:
        if prop(t, "UnitFileState") == "disabled":
            ctl("enable", t)
            changes.append(("enabled", t))
        if prop(t, "ActiveState") != "active":
            ctl("start", t)
            changes.append(("started", t))
    for t in TIMERS:
        end = time.monotonic() + 60
        while True:
            status = show(t, "UnitFileState", "ActiveState", "SubState")
            line = ctl("list-timers", "--all", "--full", "--no-legend", t)
            if (status.get("UnitFileState") == "enabled" and status.get("ActiveState") == "active"
                    and status.get("SubState") == "waiting" and t in line.split()
                    and line.split()[0].lower() not in ("-", "n/a", "never")):
                say("NEXT", t, " ".join(line.split()[:4]))
                break
            require(time.monotonic() < end, "NO_NEXT_RUN " + t)
            time.sleep(2)


def resume():
    preflight()
    if prop(FETCH, "ActiveState") == "failed" or prop(FETCH, "Result") not in ("", "success"):
        previous_fetch = start_time(FETCH)
        say("RETRY_EXISTING_DOWNLOAD")
        ctl("start", "--no-block", FETCH)
        wait_done(FETCH, previous_fetch, time.monotonic() + 600)
        preflight()
    practice = BASE/"arcane-v1/practice/latest.json"
    report = BASE/"unity-core-v1/coordination.json"
    history = BASE/"unity-core-v1/arcane-memory-v1/history.sqlite3"
    old_p, old_r = stamp(practice), stamp(report)
    previous = None
    if old_p:
        try:
            previous = lesson(read(practice)[0])
        except (ValueError, Stop):
            say("PRIOR_PRACTICE_INVALID")
    changes = []
    try:
        connect(changes)
        starts = {s: start_time(s) for s in (LEARN, UNITY, REVIEW)}
        require(all(prop(s, "ActiveState") in ("inactive", "failed") for s in SERVICES),
                "BUSY_BEFORE_START")
        require(stamp(practice) == old_p and stamp(report) == old_r, "RACE_BEFORE_START")
        ctl("start", "--no-block", LEARN)
        wait_done(LEARN, starts[LEARN], time.monotonic() + 3900)
        wait_done(UNITY, starts[UNITY], time.monotonic() + 1300)
        wait_done(REVIEW, starts[REVIEW], time.monotonic() + 1300)
        key, change = verify(practice, report, history, old_p, old_r, previous)
        say("VERIFIED_CHAIN", key, "trials=3", "unity=ok", "history=ok", "review_exit=0", change)
        activate_timers(changes)
        require(verify(practice, report, history, old_p, old_r, previous) == (key, change),
                "CHANGED_DURING_ACTIVATION")
        for s in SERVICES:
            require(prop(s, "ActiveState") != "failed", "FAILED_AFTER_TIMERS " + s)
        say("ARCANE_ACTIVE", key, "timers=3/3", change)
    except BaseException:
        rollback(changes)
        raise


def main():
    if os.geteuid() != 0 or sys.argv[1:] != ["activate"] or not sys.flags.isolated:
        raise Stop("ROOT_ISOLATED_ACTIVATION_ONLY")
    os.umask(0o022)
    with open("/run/nasuraya-arcane-resume.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        resume()


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        say("STOP", str(e))
        sys.exit(1)
    except Exception as e:
        say("STOP", type(e).__name__)
        sys.exit(1)
