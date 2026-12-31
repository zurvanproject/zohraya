"""Ubuntu service check. Read-only unless --retry is explicitly passed."""
import argparse
import fcntl
import json
import re
import subprocess
import urllib.request
from urllib.error import HTTPError

M = "nasuraya-moltbook-readonly.service"
Z = "nasuraya-zurvan-perspective.service"
UNITS = ("nasuraya-bridge.service", "ollama.service", "nasuraya-qwen-local.service",
         "nasuraya-agent-integration.timer", "nasuraya-cognitive-growth.timer",
         "nasuraya-feedback.timer", "nasuraya-arcane-learn.service", M, Z)


def run(*cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=12, errors="replace", text=True)
        return p.stdout if not p.returncode else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def state(unit):
    fields = "LoadState,ActiveState,SubState,Result,Type,InvocationID,ExecMainStatus,ExecMainStartTimestampMonotonic,Restart"
    data = run("systemctl", "show", unit, "-p", fields)
    return dict(line.split("=", 1) for line in data.splitlines() if "=" in line)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check(url, key):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(url, timeout=8) as r:
            data = json.loads(r.read(512001))
            if isinstance(data, dict) and isinstance(data.get(key), list):
                return "ok" if data[key] else "empty"
            return "schema"
    except HTTPError as err:
        return str(err.code)
    except (ValueError, OSError):
        return "unavailable"


def reason(s):
    iid = s.get("InvocationID", "")
    if not re.fullmatch("[0-9a-f]{32}", iid) or iid == "0"*32:
        return "unknown"
    log = run("journalctl", "--no-pager", "-o", "cat", "-n", "60",
              "_SYSTEMD_INVOCATION_ID=" + iid)
    for pattern, label in [
        (r"\b(401|403)\b|unauthorized|forbidden", "access-denied"),
        (r"\b429\b|rate limit", "rate-limited"),
        (r"permission denied|no such file|missing.*key|model.*not found|certificate", "configuration"),
        (r"timed out|timeout|connection refused|temporary failure|\b(502|503|504)\b", "transient"),
        ("LOCAL_INFERENCE_FAILED", "inference-failed")]:
        if re.search(pattern, log, re.I):
            return label
    return "unknown"


def eligible(unit, s, why, probe):
    return (unit in (M, Z) and s.get("LoadState") == "loaded"
            and s.get("ActiveState") == "failed" and s.get("Type") == "oneshot"
            and s.get("Restart") == "no" and why == "transient" and probe == "ok"
            and int(s.get("ExecMainStartTimestampMonotonic") or 0) > 0)


def inspect(unit, retry):
    s = state(unit)
    print(unit, *(s.get(k, "?") for k in ("ActiveState", "SubState", "Result")), flush=True)
    if unit not in (M, Z) or s.get("ActiveState") != "failed":
        return
    why = reason(s)
    if unit == M:
        probe = check("https://www.moltbook.com/api/v1/posts?sort=new&limit=5", "posts")
    else:
        probe = check("http://127.0.0.1:11434/api/tags", "models")
    print("  cause=", why, " dependency=", probe, flush=True)
    if not retry or not eligible(unit, s, why, probe) or state(unit) != s:
        return
    try:
        p = subprocess.run(["systemctl", "start", unit], capture_output=True, timeout=180)
    except subprocess.TimeoutExpired:
        print("  check pending; job may still be running")
        return
    after = state(unit)
    changed = int(after.get("ExecMainStartTimestampMonotonic") or 0) > int(s["ExecMainStartTimestampMonotonic"])
    verified = (p.returncode == 0 and changed and after.get("Result") == "success"
                and after.get("ExecMainStatus") == "0"
                and after.get("ActiveState") in ("inactive", "active"))
    print("  retry:", "service exited successfully" if verified else "unverified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retry", action="store_true")
    args = parser.parse_args()
    with open("/run/nasu-service-check.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in UNITS:
            inspect(name, args.retry)
