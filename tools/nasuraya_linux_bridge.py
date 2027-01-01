#!/usr/bin/env python3
"""Nasuraya Ubuntu Bridge: GitHub issue relay with fixed, bounded commands.
Runs as the unprivileged nasuraya account. Never executes submitted shell text.
"""
import datetime
import fcntl
import importlib.util
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

OWNER = "zurvanproject"
REPO = "zurvanproject/zohraya"
ISSUE = 212
BASE = "https://api.github.com"
HOME = pathlib.Path("/var/lib/nasuraya")
TOKEN_PATH = HOME / "github-token"
SEEN_PATH = HOME / "seen.json"
PROJECT = HOME / "zohraya"
COMMAND_RE = re.compile(r"(?m)^\s*nasu-linux:\s*(status|disk|python|repo|sync|test|offline|awake-stage|awake-status|awake-activate|help)\s*$", re.I)
RESULT_RE = re.compile(r"\Anasu-linux-result request_id=(\d+)\b")

ISSUE_PATH = f"/repos/{REPO}/issues/{ISSUE}"
COMMENTS_PATH = ISSUE_PATH + "/comments"
STATE_PATH = HOME / "bridge-state-v2.json"
INSTALLED = pathlib.Path("/usr/local/lib/nasuraya/bridge.py")
MAX_PAGE_BYTES = 16 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(method, path, data=None):
    token = TOKEN_PATH.read_text(encoding="utf-8").strip()
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Nasuraya-Linux-Bridge/2.0",
    }
    payload = None if data is None else json.dumps(data).encode("utf-8")
    if payload is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=payload, headers=headers, method=method)
    with urllib.request.build_opener(NoRedirect).open(request, timeout=25) as resp:
        raw = resp.read(MAX_PAGE_BYTES + 1)
        if len(raw) > MAX_PAGE_BYTES:
            raise ValueError("Oversized API response")
        return json.loads(raw.decode("utf-8"))


def command(argv, timeout=30, cwd=PROJECT):
    try:
        result = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True,
                                timeout=timeout, check=False, env={
                                    "PATH": "/usr/local/bin:/usr/bin:/bin",
                                    "HOME": str(HOME), "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0",
                                })
        if "-m" in argv and "unittest" in argv:
            # Never return a traceback, local paths or captured user data to the public queue.
            summary = re.search(r"(?m)^Ran (\d+) tests? in ([\d.]+)s$", result.stderr)
            counts = " tests=" + summary[1] + " elapsed=" + summary[2] + "s" if summary else ""
            return f"exit={result.returncode}" + counts
        output = (result.stdout + "\n" + result.stderr).strip()
        return "exit=" + str(result.returncode) + "\n" + output[:2600]
    except subprocess.TimeoutExpired:
        return "Timed out after " + str(timeout) + " seconds"
    except Exception as exc:
        return "Execution error: " + type(exc).__name__


def dispatch(action):
    if action == "status":
        return command(["/usr/bin/uname", "-sr"]) + "\n" + command(["/usr/bin/uptime", "-p"])
    if action == "disk":
        return command(["/usr/bin/df", "-h", "/"]) + "\n" + command(["/usr/bin/free", "-h"])
    if action == "python":
        return command(["/usr/bin/python3", "--version"])
    if action == "repo":
        return repo_status()
    if action == "sync":
        return sync_main()
    if action == "test":
        return command(["/usr/bin/python3", "-m", "unittest", "discover",
                        "-s", "examples/nasuraya_agent_loop/tests", "-v"], timeout=240)
    if action == "offline":
        return command(["/usr/bin/python3", "/usr/local/lib/nasuraya/continuity.py", "status"]) + "\n" + command(
            ["/usr/bin/python3", "/usr/local/lib/nasuraya/continuity.py", "verify"])
    if action == "awake-stage":
        return command(["/usr/bin/bash", str(PROJECT / "tools/nasuraya_stage_awake_unprivileged.sh")], timeout=180)
    if action == "awake-status":
        return command(["/usr/bin/python3", "-m", "tadash_awake", "status", "--root",
                        str(HOME / "awake-stage")], cwd=HOME / "awake-src")
    if action == "awake-activate":
        return command(["/usr/bin/python3", "/usr/local/lib/nasuraya/awake_activate.py"], timeout=20)
    return "Allowed: status, disk, python, repo, sync, test, offline, awake-stage, awake-status, awake-activate, help. No arbitrary shell."


def repo_status():
    branch = command(["/usr/bin/git", "symbolic-ref", "--short", "HEAD"])
    revision = command(["/usr/bin/git", "rev-parse", "HEAD"])
    changes = command(["/usr/bin/git", "status", "--porcelain"])
    if not re.fullmatch(r"exit=0\n[0-9a-f]{40}", revision) or not changes.startswith("exit=0\n"):
        return "exit=1 repository unavailable"
    return (revision + "\nmain=" + str(branch == "exit=0\nmain")
            + " clean=" + str(changes == "exit=0\n"))


def sync_main():
    if not repo_status().endswith("main=True clean=True"):
        return "exit=1 sync requires a clean main branch"
    origin = command(["/usr/bin/git", "remote", "get-url", "origin"])
    url = f"https://github.com/{REPO}"
    if origin not in ("exit=0\n" + url, "exit=0\n" + url + ".git"):
        return "exit=1 unexpected origin"
    result = command(["/usr/bin/git", "pull", "--ff-only", "origin", "main"], timeout=90)
    if not result.startswith("exit=0\n"):
        return "exit=1 sync failed or timed out"
    current = repo_status()
    fetched = command(["/usr/bin/git", "rev-parse", "FETCH_HEAD"])
    if not current.endswith("main=True clean=True") or current.rsplit("\n", 1)[0] != fetched:
        return "exit=1 checkout differs from fetched main"
    return current


def all_comments(since):
    comments = []
    query = "?per_page=100" + ("&since=" + since if since else "")
    page = 1
    while True:
        batch = api("GET", COMMENTS_PATH + query + f"&page={page}")
        if not isinstance(batch, list) or len(batch) > 100:
            raise ValueError("Invalid comments page")
        comments.extend(batch)
        if len(batch) < 100:
            return comments
        page += 1


def save(path, value):
    """Persist a private file before exposing a command to side effects."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        pathlib.Path(name).unlink(missing_ok=True)


def seen_load():
    if not SEEN_PATH.exists():
        return set()
    ids = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
    if not isinstance(ids, list) or not all(re.fullmatch(r"[1-9][0-9]*", str(i)) for i in ids):
        raise ValueError("Invalid seen list")
    return set(map(str, ids))


def timestamp(value):
    return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def state_load():
    if not STATE_PATH.exists():
        return {"since": None, "pending": None}
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if set(state) != {"since", "pending"}:
        raise ValueError("Invalid bridge state")
    if state["since"] is not None:
        timestamp(state["since"])
        if not SEEN_PATH.is_file():
            raise RuntimeError("Missing seen list after initialization")
    pending = state["pending"]
    if pending is not None:
        if (not re.fullmatch(r"[1-9][0-9]*", pending["id"])
                or not re.fullmatch("[a-z][a-z0-9-]*", pending["action"])
                or not (pending["result"] is None or isinstance(pending["result"], str))):
            raise ValueError("Invalid pending request")
    return state


def owned(item):
    return (item.get("user") or {}).get("login") == OWNER


def parse_action(body, allowed):
    # Existing NISH producers append a note after a blank line. Never pass it to dispatch.
    first, _, note = body.replace("\r\n", "\n").strip().partition("\n\n")
    if "\n" in first or "nasu-linux:" in note.lower():
        return None
    match = allowed.fullmatch(first)
    return match[1].lower() if match else None


def finish(state, completed):
    # A crash while dispatching leaves an ambiguous result. Do not retry the action.
    pending = state["pending"]
    request_id, action = pending["id"], pending["action"]
    if request_id not in completed:
        result = pending["result"]
        if result is None:
            result = "UNKNOWN: interrupted during execution. Verify locally before resubmitting."
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        receipt = (f"nasu-linux-result request_id={request_id}\n"
                   f"action={action}; utc={now}\nhost=ubuntu-iran; result:\n```text\n"
                   f"{result[:3500]}\n```")
        posted = api("POST", COMMENTS_PATH, {"body": receipt})
        if not owned(posted) or posted.get("body") != receipt:
            raise ValueError("Receipt not confirmed")
    state["pending"] = None
    save(STATE_PATH, state)
    print("Receipt confirmed", request_id, action, flush=True)


def poll(handlers=None):
    issue = api("GET", ISSUE_PATH)
    if issue.get("state") != "open" or not owned(issue):
        raise RuntimeError("Expected issue owner/open state mismatch")
    state, seen = state_load(), seen_load()
    comments = all_comments(state["since"])
    completed = set()
    requests = {}
    newest = None
    for item in comments:
        created = timestamp(item["created_at"])
        newest = max(newest or created, created)
        if not owned(item) or item.get("updated_at") != item["created_at"]:
            continue
        body = item.get("body") or ""
        receipt = RESULT_RE.match(body)
        if receipt:
            completed.add(receipt[1])
            continue
        action = parse_action(body, handlers.COMMAND_RE if handlers else COMMAND_RE)
        if action:
            requests[str(item["id"])] = (action, created)
    # Backward-compatible seen.json doubles as a rollback guard for the v1 daemon.
    if state["pending"] is not None:
        seen.add(state["pending"]["id"])
    if completed - seen or state["pending"] is not None or not SEEN_PATH.exists():
        seen.update(completed)
        save(SEEN_PATH, sorted(seen))
    if state["pending"] is not None:
        finish(state, completed)
    bootstrap_cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
    for request_id, (action, created) in requests.items():
        if request_id in seen:
            continue
        # A first installation must not replay old, unanswered maintenance commands.
        if not state["since"] and created < bootstrap_cutoff:
            seen.add(request_id)
            save(SEEN_PATH, sorted(seen))
            continue
        state["pending"] = {"id": request_id, "action": action, "result": None}
        save(STATE_PATH, state)
        seen.add(request_id)
        save(SEEN_PATH, sorted(seen))
        if handlers and action not in {"status", "repo", "sync", "test"}:
            result = handlers.dispatch(action)
        else:
            result = dispatch(action)
        if action == "help":
            result += " Bridge transport v2."
        state["pending"]["result"] = result[:3500]
        save(STATE_PATH, state)
        finish(state, completed)
    # Advance only after a complete, successful pass. Include timestamp ties and late visibility.
    if newest:
        checkpoint = (newest - datetime.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not state["since"] or checkpoint > state["since"]:
            state["since"] = checkpoint
            save(STATE_PATH, state)


def retry_delay(exc, failures):
    delay = min(600, 10 * 2 ** min(failures - 1, 6))
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 429):
            delay = max(delay, 60)
        headers = exc.headers or {}
        retry = headers.get("Retry-After", "")
        if retry.isdecimal():
            delay = max(delay, int(retry))
        reset = headers.get("X-RateLimit-Reset", "")
        if headers.get("X-RateLimit-Remaining") == "0" and reset.isdecimal():
            delay = max(delay, int(reset) - time.time() + 1)
    return delay + random.uniform(0, 5)


def installed_handlers():
    """Load only the fixed administrator-installed handlers as the service user."""
    if INSTALLED.is_symlink() or INSTALLED.stat().st_uid != 0 or INSTALLED.stat().st_mode & 0o022:
        raise RuntimeError("Untrusted installed bridge")
    spec = importlib.util.spec_from_file_location("nasu_installed", INSTALLED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if ((module.OWNER, module.REPO, module.ISSUE, module.HOME, module.PROJECT) !=
            (OWNER, REPO, ISSUE, HOME, PROJECT) or not callable(module.dispatch)
            or not module.COMMAND_RE.fullmatch("nasu-linux: help")
            or module.COMMAND_RE.fullmatch("nasu-linux: invalid; command")):
        raise RuntimeError("Incompatible installed bridge")
    return module


def main():
    if os.geteuid() == 0:
        sys.exit("Refusing to run as root")
    if sys.argv[1:] not in ([], ["--installed"], ["--check-installed"]):
        sys.exit("Unknown option")
    handlers = installed_handlers() if sys.argv[1:] else None
    if sys.argv[1:] == ["--check-installed"]:
        seen_load()
        state_load()
        print("Installed handlers and local state checked")
        return
    with (HOME / "bridge-v2.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        failures = 0
        online = verified = False
        while True:
            try:
                if not verified:
                    if api("GET", "/user").get("login") != OWNER:
                        raise RuntimeError("Unexpected token owner")
                    verified = True
                poll(handlers)
                if failures or not online:
                    print("Bridge v2 poll OK", flush=True)
                    online = True
                delay, failures = 40, 0
            except Exception as exc:
                verified = False
                failures += 1
                delay = retry_delay(exc, failures)
                print("Poll error", type(exc).__name__, getattr(exc, "code", "-"),
                      "retry seconds", round(delay), flush=True)
            time.sleep(delay)


if __name__ == "__main__":
    main()
