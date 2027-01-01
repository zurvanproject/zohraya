#!/usr/bin/python3
"""One-shot Ubuntu operator check. Never installed, dispatched or run by the bridge.

A separate controller queues only 'repo'. For each trial a transient systemd
timer clears the *service-only* denial even if the controller dies. Count
inotify events, not just public receipts. Never collect command lines or tokens.
"""
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import time

UNIT = "nasuraya-bridge.service"
BIN = Path("/usr/local/lib/nasuraya/bridge-transport-v2.py")
SHA = "34ac56586085e51217ff633a20bfc2dfafdff27507e91b6a63089681d1e79a88"
RESTORE = ["/usr/bin/systemctl", "set-property", "--runtime", UNIT, "IPAddressDeny="]
SAFE_ENV = {"LANG": "C.UTF-8", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"}
CLOCK = time.monotonic
TAG = secrets.token_hex(4)


class Stop(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def run(*argv, limit=12):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=limit,
                            env=SAFE_ENV, cwd="/", check=False)
    require(result.returncode == 0, "failed: " + Path(argv[0]).name + " " + argv[1])
    return result.stdout.strip()


def properties():
    keys = "User,ExecStart,MainPID,InvocationID,ActiveState,TasksCurrent,IPAddressAllow,IPAddressDeny"
    result = run("systemctl", "show", "--all", "--property=" + keys, UNIT)
    return dict(row.split("=", 1) for row in result.splitlines() if "=" in row)


def check_service(identity=None, blocked=False):
    p = properties()
    pair = (p["MainPID"], p["InvocationID"])
    require(p["ActiveState"] == "active" and p["User"] == "nasuraya" and
            str(BIN) + " --installed" in p["ExecStart"] and int(pair[0]) > 1 and
            re.fullmatch("[0-9a-f]{32}", pair[1]), "unexpected bridge service")
    require(identity is None or pair == identity, "bridge restarted")
    require(not p["IPAddressAllow"] and bool(p["IPAddressDeny"]) == blocked,
            "unexpected service IP settings")
    return pair


# Only the existing service account calls the installed API. No new credentials.
CLIENT = r"""
import datetime, importlib.util, json, os, re, sys
if os.geteuid() == 0:
    raise SystemExit(2)
spec = importlib.util.spec_from_file_location('transport',sys.argv[1])
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
op, arg = sys.argv[2:]
if op == 'preflight':
    issue = b.api('GET', b.ISSUE_PATH)
    ok = (b.api('GET','/user').get('login') == b.OWNER and b.owned(issue)
          and issue.get('state') == 'open' and b.state_load()['pending'] is None)
    if ok:
        allowed = b.installed_handlers().COMMAND_RE
        seen = b.seen_load()
        recent = b.all_comments(b.state_load()['since'])
        ok = not any(b.owned(i) and str(i['id']) not in seen and
                     b.parse_action(i.get('body') or '',allowed) for i in recent)
    print(json.dumps(ok))
elif op == 'post' and re.fullmatch(r'[0-9a-f]{8}-[123]',arg):
    body = 'nasu-linux: repo\n\nBridge check ' + arg
    item = b.api('POST',b.COMMENTS_PATH,{'body':body})
    if not b.owned(item) or item['body'] != body:
        raise ValueError()
    print(json.dumps([item['id'],item['created_at']]))
elif op == 'verify':
    ids, created = json.loads(arg)
    since = (b.timestamp(created) - datetime.timedelta(seconds=5)).strftime('%Y-%m-%dT%H:%M:%SZ')
    seen = b.seen_load()
    comments = b.all_comments(since)
    out = []
    for rid in ids:
        receipts = [i for i in comments if b.owned(i) and
                    i['body'].startswith('nasu-linux-result request_id='+str(rid)+'\n')]
        valid = [i for i in receipts if '\naction=repo;' in i['body']
                 and re.search(r'\nexit=0\n[0-9a-f]{40}\nmain=True clean=True\n',i['body'])]
        out.append([len(receipts), len(valid), str(rid) in seen])
    state = b.state_load()
    if state['pending'] is not None:
        raise ValueError()
    target = None
    if len(receipts) == 1:
        target = (b.timestamp(receipts[0]['created_at']) -
                  datetime.timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    print(json.dumps([out, state['since'], target]))
else:
    raise ValueError()
"""


def client(op, arg=""):
    raw = run("runuser", "-u", "nasuraya", "--", "/usr/bin/python3", "-I", "-B",
              "-c", CLIENT, str(BIN), op, arg, limit=35)
    return json.loads(raw)


class Evidence:
    """Observe only move-to names and executable open/close events, no file contents."""
    def __init__(self):
        lib = ctypes.CDLL(None, use_errno=True)
        self.fd = lib.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        require(self.fd >= 0, "inotify unavailable")
        self.git = lib.inotify_add_watch(self.fd, b"/usr/bin/git", 0x20 | 0x10 | 8)
        self.home = lib.inotify_add_watch(self.fd, b"/var/lib/nasuraya", 0x80)
        require(min(self.git, self.home) >= 0, "cannot observe execution")
        self.events = ""

    def read(self):
        while True:
            try:
                buf = os.read(self.fd, 65536)
            except BlockingIOError:
                return self.events
            pos = 0
            while pos < len(buf):
                wd, mask, _, size = struct.unpack_from("iIII", buf, pos)
                pos += 16
                name = buf[pos:pos+size].split(b"\0")[0]
                pos += size
                require(not mask & (0x4000 | 0x8000 | 0x2000), "event loss")
                if wd == self.git:
                    self.events += "G" if mask & 0x20 else "C"
                elif wd == self.home:
                    if name == b"seen.json":
                        self.events += "R"
                    elif name == b"bridge-state-v2.json":
                        self.events += "S"


def logs(identity, after):
    raw = run("journalctl", "--no-pager", "-q", "-o", "json", "-n", "80",
              "_SYSTEMD_INVOCATION_ID=" + identity[1], "_PID=" + identity[0])
    rows = [json.loads(row) for row in raw.splitlines() if row]
    return [r["MESSAGE"] for r in rows if int(r["__MONOTONIC_TIMESTAMP"]) > after * 1e6]


def wait_until(check, deadline, reason):
    while CLOCK() < deadline:
        if check():
            return
        time.sleep(2)
    raise Stop(reason)


def deny_and_queue(identity, n, watch):
    baseline = watch.read()
    guard = "nasu-link-restore-" + TAG + "-" + str(n)
    run("systemd-run", "--quiet", "--collect", "--unit=" + guard, "--on-active=120s",
        "--timer-property=AccuracySec=1s", *RESTORE)
    run("systemctl", "is-active", "--quiet", guard + ".timer")
    start = CLOCK()
    try:
        run(*RESTORE[:-1], "IPAddressDeny=any")
        check_service(identity, blocked=True)
        print(f"{n} BRIDGE_IP_OFF watchdog=120s", flush=True)
        req, created = client("post", TAG + "-" + str(n))
        require(type(req) is int and req > 0, "invalid response")
        print(f"{n} QUEUED id={req}", flush=True)

        def disconnected():
            rows = logs(identity, start)
            require(not any(m.startswith("Receipt confirmed") for m in rows),
                    "traffic during denial")
            return any(re.match(r"Poll error (URLError|TimeoutError|ConnectionError|ConnectionResetError|OSError) ", m)
                       for m in rows)

        wait_until(disconnected, start + 92, "no verified network error")
        check_service(identity, blocked=True)
        require(watch.read() == baseline, "execution or local changes during denial")
        require(CLOCK() - start < 100, "watchdog margin exceeded")
    finally:
        # Never cancel the independent timer before verifying the effective reset.
        run(*RESTORE)
        require(properties()["IPAddressDeny"] == "", "reset not confirmed: watchdog remains armed")
        restored = CLOCK()
        print(f"{n} BRIDGE_IP_RESTORED blocked={restored-start:.1f}s", flush=True)
        run("systemctl", "stop", guard + ".timer")
    return req, created, restored


def counts(events, n):
    # journal reservation, seen marker, three git calls, result, ACK, optional cursor.
    return bool(re.fullmatch(r"(?:SRGCGCGCSSS?){" + str(n) + "}", events))


def check_events(events, n, cursor, target, previous=None):
    if previous is None:
        require(counts(events, n), "ambiguous execution count or unrelated Git activity")
    else:
        # The next poll sees our own last receipt for the first time. It can
        # move the cursor once, but cannot reserve or run another command.
        prior_events, prior_cursor = previous
        require(counts(prior_events, n), "missing initial execution evidence")
        require(cursor == target and prior_cursor <= cursor, "receipt cursor not confirmed")
        expected = prior_events + ("S" if prior_cursor < cursor else "")
        require(events == expected, "extra events in observation window")
    return events, cursor


def verify(identity, watch, requests, first, began, previous=None):
    check_service(identity)
    metrics, cursor, target = client("verify", json.dumps([requests, first]))
    require(metrics == [[1, 1, True]] * len(requests), "receipt or local state mismatch")
    acknowledgements = [s for s in logs(identity, began) if s.startswith("Receipt confirmed ")]
    require(acknowledgements == [f"Receipt confirmed {i} repo" for i in requests],
            "missing, duplicate or concurrent command")
    return check_events(watch.read(), len(requests), cursor, target, previous)


def exercise():
    identity = check_service()
    require(client("preflight") is True, "queue not idle or API unavailable")
    watch = Evidence()
    requests = []
    began = CLOCK()
    for n in (1, 2, 3):
        check_service(identity)
        require(properties().get("TasksCurrent") == "1", "bridge busy or task accounting unavailable")
        req, created, restored = deny_and_queue(identity, n, watch)
        if not requests:
            first = created
        requests.append(req)

        def recovered():
            rows = logs(identity, restored)
            return f"Receipt confirmed {req} repo" in rows and "Bridge v2 poll OK" in rows

        wait_until(recovered, restored + 130, "no fresh successful poll and matching ACK")
        elapsed = CLOCK() - restored
        snapshot = verify(identity, watch, requests, first, began)
        print(f"{n} RECOVERED within={elapsed:.1f}s id={req} git_calls=3 receipt=1 same_process=yes", flush=True)
    time.sleep(55)
    verify(identity, watch, requests, first, began, snapshot)
    print("PASS 3/3 | same process | 3 repo requests | 9 git calls | 3 receipts | IP restored", flush=True)


def main():
    require(os.geteuid() == 0 and sys.argv[1:] == ["--three"], "operator only: --three")
    with open("/run/nasuraya-bridge-upgrade.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not BIN.is_symlink() and BIN.stat().st_uid == 0 and not BIN.stat().st_mode & 0o022 and
                hashlib.sha256(BIN.read_bytes()).hexdigest() == SHA, "unexpected bridge build")
        print("BEGIN", TAG, flush=True)
        exercise()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("INCONCLUSIVE", str(exc) if isinstance(exc, Stop) else type(exc).__name__, flush=True)
        sys.exit(1)
