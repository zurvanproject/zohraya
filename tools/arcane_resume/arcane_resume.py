"""Resume the installed Arcane -> Unity -> review chain on one Ubuntu host."""
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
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
    key, new_lesson = match(raw, receipt, history)
    require(stamp(practice) == ps and stamp(report) == rs, "INPUT_CHANGED")
    return key[:12], ("FIRST_OBSERVED" if old_lesson is None else
                      "REPEATED_LESSON" if old_lesson == new_lesson else "CHANGED_LESSON")


def match(raw, receipt, history):
    """Content agreement only. Never infer that a new lesson was written."""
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
    return key, new_lesson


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


# The sidecar inherits the unit's working directory, identity and restrictions.
# Keep the original program, its SQL, prompt, schema and validation in place.
RESPONSE_HELPERS = '''
import json as _json

def _check_storage():
    # Run inside the review unit with its real user and filesystem protections.
    import os, sqlite3
    from contextlib import closing
    db = "history.sqlite3"
    if not os.path.isfile(db) or os.path.islink(db):
        raise SystemExit("REVIEW_V2 DB_PATH")
    try:
        for path in (".", db):
            st = os.statvfs(path)
            if st.f_flag & os.ST_RDONLY:
                raise SystemExit("REVIEW_V2 READ_ONLY")
            if not st.f_bavail or (st.f_files and not st.f_favail):
                raise SystemExit("REVIEW_V2 NO_SPACE")
            if not os.access(path, os.W_OK, effective_ids=True):
                raise SystemExit("REVIEW_V2 NOT_WRITABLE")
        with closing(sqlite3.connect("file:history.sqlite3?mode=rw", uri=True, timeout=3)) as c:
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN IMMEDIATE")
            c.rollback()
    except sqlite3.Error as exc:
        name = getattr(exc, "sqlite_errorname", "DB_ERROR")
        raise SystemExit("REVIEW_V2 " + name) from None
    except OSError:
        raise SystemExit("REVIEW_V2 STORAGE_OS_ERROR") from None

_check_storage()

def _compact(payload):
    msg = payload["messages"][0]
    schema = payload.get("format")
    if msg["role"] != "system" or not isinstance(schema, dict) or schema.get("type") != "object":
        raise SystemExit("REVIEW_V2 REQUEST_SHAPE")
    names = ("critique", "revision", "test")
    props = schema.get("properties", {})
    if (not isinstance(props, dict) or set(props).difference(names)
            or set(schema.get("required", ())).difference(names)):
        raise SystemExit("REVIEW_V2 REQUEST_FIELDS")
    # Keep any existing field constraints. No fallback to unstructured generation.
    props = {k: props.get(k, {"type": "string"}) for k in names}
    if not all(isinstance(v, dict) and v.get("type") == "string" for v in props.values()):
        raise SystemExit("REVIEW_V2 REQUEST_FIELDS")
    payload["format"] = dict(schema, properties=props, required=list(names), additionalProperties=False)
    payload["stream"] = False
    msg["content"] += (
        "\\nReturn exactly one JSON object. Start with { and end with }. "
        "Use these required keys in order: critique, revision, test. "
        "Write one short Persian sentence per field, about 12 to 22 words. "
        "Specify a measurable comparison in test. No markdown or extra commentary."
    )
    return payload


def _unique_pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise SystemExit("REVIEW_V2 DUPLICATE_KEY")
    return obj


def _envelope(response):
    try:
        packet = _json.load(response)
    except (ValueError, UnicodeError):
        raise SystemExit("REVIEW_V2 HTTP_JSON") from None
    if not isinstance(packet, dict) or packet.get("error"):
        raise SystemExit("REVIEW_V2 API_ERROR")
    if packet.get("done_reason") == "length":
        raise SystemExit("REVIEW_V2 TOKEN_LIMIT")
    if packet.get("done") is not True or packet.get("done_reason") != "stop":
        raise SystemExit("REVIEW_V2 INCOMPLETE")
    return packet

def _draft(packet):
    message = packet.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise SystemExit("REVIEW_V2 EMPTY_CONTENT")
    try:
        data = _json.loads(text, object_pairs_hook=_unique_pairs)
    except ValueError:
        raise SystemExit("REVIEW_V2 CONTENT_JSON") from None
    if not isinstance(data, dict) or set(data) != {"critique", "revision", "test"}:
        raise SystemExit("REVIEW_V2 DRAFT_SHAPE")
    return data
'''


def sidecar(original, src):
    """Apply four expression edits to a recognized v1 program, never run it here."""
    code = src.decode("utf-8")
    tree = ast.parse(code)
    strings = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    normalized = " ".join(" ".join(strings).lower().split()).replace(" ", "")
    for marker in ("review_tries", "coalesce(t.n,0)<3", "orderbycoalesce(t.n,0),h.rowidlimit1",
                   "review='pending'", "review='draft'", "invalid_draft", "auto_draft_ok",
                   "critique", "revision", "test", "qwen3:4b-instruct", "textual-simulation"):
        require(marker in normalized, "REVIEW_VERSION " + marker)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]

    def one(name, predicate=lambda node: True):
        matches = [c for c in calls if ast.unparse(c.func) == name and predicate(c)]
        require(len(matches) == 1, "REVIEW_CALL " + name)
        return matches[0]

    conn = one("http.client.HTTPConnection")
    require([ast.literal_eval(arg) for arg in conn.args] == ["127.0.0.1", 11434],
            "REVIEW_ENDPOINT")
    timeout = [k.value for k in conn.keywords if k.arg == "timeout"]
    require(len(timeout) == 1 and ast.literal_eval(timeout[0]) in (480, 1200), "REVIEW_TIMEOUT")
    req = one("c.request")
    require(len(req.args) >= 3 and [ast.literal_eval(arg) for arg in req.args[:2]]
            == ["POST", "/api/chat"], "REVIEW_API")
    body = one("json.dumps", lambda c: c.args and ast.unparse(c.args[0]) == "q")
    require(body in ast.walk(req.args[2]), "REVIEW_PAYLOAD")
    outer = one("json.load", lambda c: ast.unparse(c) == "json.load(res)")
    inner = one("json.loads", lambda c: ast.unparse(c) == "json.loads(out['message']['content'])")
    edits = [(timeout[0], b"1200"), (body.args[0], b"_compact(q)"),
             (outer, b"_envelope(res)"), (inner, b"_draft(out)")]
    lines = src.splitlines(keepends=True)
    for node, new in sorted(edits, key=lambda pair: (pair[0].lineno, pair[0].col_offset),
                            reverse=True):
        require(node.lineno == node.end_lineno, "MULTILINE_EXPRESSION")
        line = lines[node.lineno-1]
        lines[node.lineno-1] = line[:node.col_offset] + new + line[node.end_col_offset:]
    guard = ("import hashlib as _hash\n"
             f"with open({str(original)!r},'rb') as _base:\n"
             f"    if _hash.sha256(_base.read()).hexdigest() != {digest(src)!r}:\n"
             "        raise SystemExit('REVIEW_V2 BASE_CHANGED')\n")
    result = (guard + RESPONSE_HELPERS).encode() + b"".join(lines)
    compile(result, "<review-sidecar>", "exec")
    return result


def snapshot():
    practice = BASE/"arcane-v1/practice/latest.json"
    report = BASE/"unity-core-v1/coordination.json"
    history = BASE/"unity-core-v1/arcane-memory-v1/history.sqlite3"
    raw, ps = read(practice)
    receipt, rs = read(report)
    key, _ = match(raw, receipt, history)
    with closing(sqlite3.connect(history.as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        joins = " FROM history h LEFT JOIN review_tries t ON h.id=t.id "
        rows = db.execute("SELECT h.id,h.review,coalesce(t.n,0)" + joins +
                          "WHERE h.sha=? AND h.source=? LIMIT 2", (key, raw)).fetchall()
        require(len(rows) == 1, "AMBIGUOUS_HISTORY")
        item, stage, attempts = rows[0]
        require(isinstance(attempts, int) and 0 <= attempts <= 3, "ATTEMPT_STATE")
        head = db.execute("SELECT h.id" + joins +
                          "WHERE h.review='pending' AND coalesce(t.n,0)<3 "
                          "ORDER BY coalesce(t.n,0),h.rowid LIMIT 1").fetchone()
    require(stamp(practice) == ps and stamp(report) == rs, "INPUT_CHANGED")
    return (key, item, ps, rs), stage, attempts, head == (item,)


def create(path, data, changes, mode):
    with path.open("xb") as f:
        changes.append(("conf", (path, data)))
        f.write(data)
        os.fchmod(f.fileno(), mode)
        f.flush()
        os.fsync(f.fileno())


def service_matches(path):
    line = prop(REVIEW, "ExecStart")
    return (line.count("argv[]=") == 1 and
            re.search(r"argv\[\]=/usr/bin/python3 (?:-I -B|-IB) " + re.escape(str(path)) +
                      r"\s*;\s*ignore_errors=no\b", line) is not None)


def review_config(script):
    return ("[Service]\nTimeoutStartSec=22min\nExecStart=\n"
            f"ExecStart=/usr/bin/python3 -I -B {script}\n").encode()


def install_review(changes):
    original = SYSTEM/(UNITY + ".d")/"review-v1.py"
    folder = SYSTEM/(REVIEW + ".d")
    secure_dir(original.parent)
    require(service_matches(original), "REVIEW_EXEC_CHANGED")
    require(prop(REVIEW, "WorkingDirectory") == str(BASE/"unity-core-v1/arcane-memory-v1")
            and prop(REVIEW, "Restart") == "no", "REVIEW_UNIT_CHANGED")
    st = original.lstat()
    require(st.st_uid == 0 and stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022,
            "UNSAFE_REVIEW_SOURCE")
    src = read(original)[0]
    new = sidecar(original, src)
    if not folder.exists():
        folder.mkdir(mode=0o755)
        changes.append(("dir", folder))
    secure_dir(folder)
    script = folder/"review-compact.py"
    conf = folder/"98-arcane-compact.conf"
    require(not script.exists() and not conf.exists(), "REVIEW_CONFIG_EXISTS")
    data = review_config(script)
    create(script, new, changes, st.st_mode & 0o644)
    os.chown(script, 0, st.st_gid)
    create(conf, data, changes, 0o644)
    ctl("daemon-reload")
    require(service_matches(script) and read(original)[0] == src and read(script)[0] == new,
            "REVIEW_OVERRIDE_NOT_APPLIED")
    return script


# The traceback for the reporter can precede the traceback for the program.
# Exempt only a proven failed .crash write, never a whole traceback.
CRASH_WRITE = re.compile(
    r"""(?:OSError: \[Errno 30\] Read-only file system|PermissionError: \[Errno 13\] Permission denied): ['"]/var/crash/[^/'"\n]+\.crash['"]""")
LOCAL_ERRORS = (
    ("DB_LOCKED", r"database (?:table |schema )?is locked"),
    ("DB_READONLY", r"readonly database|read-only database"),
    ("DB_OPEN", r"unable to open database file"),
    ("NO_SPACE", r"No space left|database or disk is full|Disk quota exceeded"),
    ("FS_READONLY", r"Read-only file system"),
    ("PERMISSION", r"Permission denied|Operation not permitted"),
    ("NOT_FOUND", r"FileNotFoundError:|No such file or directory"),
    ("SQLITE", r"sqlite3\.\w+Error:"),
    ("OS_ERROR", r"(?:OSError|PermissionError|IsADirectoryError|NotADirectoryError):"),
)


def response_stage(lines):
    if not any(re.match(r"(?:json\.decoder\.)?JSONDecodeError:", m) for m in lines):
        return None
    for m in reversed(lines):
        code = "".join(m.split()).replace("'", '"')
        if 'json.loads(out["message"]["content"])' in code:
            return "CONTENT_JSON"
        if "out=json.load(res)" in code:
            return "HTTP_JSON"
    return None


def classify(lines):
    """Use chronological messages. Return fixed codes, never a path or a free-form exception."""
    problems = []
    for i, line in enumerate(lines):
        for label, pattern in LOCAL_ERRORS:
            if re.search(pattern, line, re.I):
                problems.append((i, label))
                break
    if problems:
        hook = "Error in sys.excepthook:"
        original = "Original exception was:"
        i = problems[0][0]
        if (len(problems) == 1 and CRASH_WRITE.fullmatch(lines[i])
                and lines.count(hook) == 1 and lines.count(original) == 1
                and lines.index(hook) < i < lines.index(original)):
            trace = lines[lines.index(original)+1:]
            stage = response_stage(trace)
            if (stage and any("apport_python_hook.py" in m for m in lines[lines.index(hook):i])
                    and any('review-v1.py", line ' in m or 'review-compact.py", line ' in m
                            for m in trace)):
                say("SECONDARY", "APPORT_CRASH_WRITE")
                return stage
        for pos, label in problems:
            target = ("CRASH_REPORT" if CRASH_WRITE.fullmatch(lines[pos]) else
                      "HISTORY" if "history.sqlite3" in lines[pos] else "OTHER")
            say("IO_DETAIL", label, target)
        return "LOCAL_IO"
    for m in reversed(lines):
        category = re.search(
            r"REVIEW_V2 [A-Z_]{1,32}|TimeoutError:|JSONDecodeError:|"
            r"OLLAMA_HTTP_[0-9]{3}|INVALID_DRAFT|RETRY_LIMIT|QUEUE_EMPTY", m)
        if category:
            if category.group() == "JSONDecodeError:":
                return response_stage(lines) or "UNKNOWN_JSON"
            return category.group()
    return "NO_DETAIL"


def failure_info(started):
    """Classify this boot's review output since the start of this invocation."""
    if not started:
        return "NO_DETAIL"
    try:
        proc = subprocess.run(["/usr/bin/journalctl", "--no-pager", "-b", "-u", REVIEW,
                               "-n", "160", "-o", "json", "--output-fields=MESSAGE"],
                              capture_output=True, timeout=8, check=True)
        messages = []
        for line in proc.stdout.splitlines():
            record = json.loads(line)
            if int(record["__MONOTONIC_TIMESTAMP"]) < started:
                continue
            message = record.get("MESSAGE")
            if not isinstance(message, str):
                return "INCOMPLETE_JOURNAL"
            messages.extend(m.strip() for m in message.splitlines())
        return classify(messages)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return "NO_DETAIL"


def explain_failure(previous):
    started = start_time(REVIEW)
    if started > previous:
        say("REVIEW_ERROR", failure_info(started))


def review_once(ticket=None):
    preflight()
    for s, d in EDGES:
        require(d in prop(s, "OnSuccess").split(), "MISSING_HOOK " + s)
    for s in SERVICES[:3]:
        require(prop(s, "ActiveState") == "inactive" and
                prop(s, "Result") in ("", "success"), "CHECK_UPSTREAM " + s)
    before = snapshot()
    identity, stage, attempts, first = before
    say("CURRENT", identity[0][:12], "tries=" + str(attempts), "queue_head=" + str(first))
    if ticket is not None:
        require(ticket == identity[0][:12] + ":" + str(attempts), "DIFFERENT_ITEM_OR_TRIES")
    require(stage == "pending", "NOT_PENDING")
    require(attempts < 3, "RETRY_LIMIT")
    require(first, "ANOTHER_ITEM_FIRST")
    changes = []
    previous = start_time(REVIEW)
    if prop(REVIEW, "ActiveState") == "failed":
        prior = failure_info(previous)
        say("LAST_REVIEW", prior)
        require(prior != "LOCAL_IO", "CHECK_STORAGE_OR_PERMISSIONS")
        require(prior in ("CONTENT_JSON", "HTTP_JSON", "TimeoutError:"),
                "UNCONFIRMED_REVIEW_CAUSE")
    elif ticket is not None:
        raise Stop("REVIEW_STATE_CHANGED")
    try:
        script = install_review(changes)
        preflight()
        require(snapshot() == before and start_time(REVIEW) == previous, "QUEUE_CHANGED")
        say("ONE_REVIEW", "attempt=" + str(attempts+1))
        ctl("start", "--no-block", REVIEW)
        try:
            wait_done(REVIEW, previous, time.monotonic() + 1370)
        except Stop:
            explain_failure(previous)
            raise
        expected = identity, "draft", attempts+1, False
        require(snapshot() == expected, "NO_MATCHING_DRAFT")
        say("DRAFT_SAVED", identity[0][:12], "approval=pending")
        activate_timers(changes)
        require(service_matches(script) and snapshot() == expected, "CHANGED_AFTER_TIMERS")
        for s in SERVICES:
            require(prop(s, "ActiveState") != "failed", "FAILED_AFTER_TIMERS " + s)
        say("REVIEW_RESTORED", "current=draft", "timers=3/3")
    except BaseException:
        rollback(changes)
        raise


def verify_staged_review():
    original = SYSTEM/(UNITY + ".d")/"review-v1.py"
    folder = SYSTEM/(REVIEW + ".d")
    script = folder/"review-compact.py"
    conf = folder/"98-arcane-compact.conf"
    for parent in (original.parent, folder):
        secure_dir(parent)
    for path in (original, script, conf):
        st = path.lstat()
        require(st.st_uid == 0 and stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022,
                "UNSAFE_REVIEW_FILE")
    require(service_matches(script) and read(conf)[0] == review_config(script)
            and read(script)[0] == sidecar(original, read(original)[0]),
            "STAGED_VERSION_MISMATCH")
    require(prop(REVIEW, "WorkingDirectory") == str(BASE/"unity-core-v1/arcane-memory-v1")
            and prop(REVIEW, "Restart") == "no", "REVIEW_UNIT_CHANGED")


def stage_review(ticket):
    """Install for the existing triggers only. Do not select or run a queue item."""
    preflight()
    for src, dst in EDGES:
        require(dst in prop(src, "OnSuccess").split(), "MISSING_HOOK " + src)
    before = snapshot()
    identity, stage, attempts, first = before
    require(ticket == identity[0][:12] + ":" + str(attempts), "DIFFERENT_ITEM_OR_TRIES")
    require(stage == "pending" and attempts < 3, "NOT_ELIGIBLE")
    say("TARGET", "pending", "tries=" + str(attempts), "FIRST" if first else "OTHER_FIRST")
    script = SYSTEM/(REVIEW + ".d")/"review-compact.py"
    previous = start_time(REVIEW)
    existing = service_matches(script)
    changes = []
    try:
        if not existing:
            require(prop(REVIEW, "ActiveState") == "failed", "REVIEW_STATE_CHANGED")
            cause = failure_info(previous)
            say("LAST_REVIEW", cause)
            require(cause == "CONTENT_JSON", "DIFFERENT_FAILURE")
            require(snapshot() == before and start_time(REVIEW) == previous
                    and prop(REVIEW, "ActiveState") == "failed", "QUEUE_CHANGED")
            install_review(changes)
        verify_staged_review()
        require(prop(REVIEW, "NeedDaemonReload") != "yes", "PENDING_RELOAD")
        waiting = sum(prop(t, "SubState") == "waiting" for t in TIMERS)
        say("TIMERS_WAITING", waiting)
        next_unity = prop(TIMERS[2], "NextElapseUSecRealtime")
        if next_unity and next_unity not in ("n/a", "0"):
            say("NEXT_UNITY", next_unity)
        # A timer can fire independently during daemon-reload. Never stop that job
        # or unlink its executable while it may be starting.
        if (start_time(REVIEW) != previous or prop(REVIEW, "ActiveState") not in
                ("inactive", "failed") or snapshot() != before):
            say("REVIEW_CONFIGURED", "STATE_CHANGED", "inspect-review")
            return
        say("REVIEW_ALREADY_STAGED" if existing else "REVIEW_STAGED",
            "tries=" + str(attempts), "no_manual_start")
    except BaseException:
        if changes and prop(REVIEW, "ActiveState") not in ("inactive", "failed"):
            say("CHECK_ROLLBACK", "REVIEW_BUSY")
        else:
            rollback(changes)
        raise


def inspect_review(prefix):
    """Report one queue position and test compatibility without installing or starting anything."""
    require(isinstance(prefix, str) and re.fullmatch(r"[a-f0-9]{12}", prefix), "INVALID_ID")
    fields = ("ExecMainStartTimestampMonotonic", "ActiveState", "Result", "ExecMainStatus")
    status = show(REVIEW, *fields)
    say("REVIEW", status.get("ActiveState", "?"), status.get("Result", "?"),
        "exit=" + status.get("ExecMainStatus", "?"))
    if status.get("ActiveState") == "failed":
        say("LAST_REVIEW", failure_info(int(status.get(fields[0]) or "0")))

    history = BASE/"unity-core-v1/arcane-memory-v1/history.sqlite3"
    require(history.resolve() == history and history.is_file(), "NO_HISTORY")
    with closing(sqlite3.connect(history.as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        joins = " FROM history h LEFT JOIN review_tries t ON h.id=t.id "
        rows = db.execute("SELECT h.id,h.review,coalesce(t.n,0)" + joins +
                          "WHERE substr(h.sha,1,12)=? LIMIT 2", (prefix,)).fetchall()
        require(len(rows) == 1, "MISSING_OR_AMBIGUOUS_TARGET")
        item, stage, attempts = rows[0]
        require(isinstance(attempts, int) and 0 <= attempts <= 3, "ATTEMPT_STATE")
        head = db.execute("SELECT h.id" + joins +
                          "WHERE h.review='pending' AND coalesce(t.n,0)<3 "
                          "ORDER BY coalesce(t.n,0),h.rowid LIMIT 1").fetchone()
        position = "EMPTY" if head is None else "FIRST" if head == (item,) else "OTHER_FIRST"
        say("TARGET", stage if stage in ("pending", "draft") else "other",
            "tries=" + str(attempts), position)
    try:
        identity, _, _, _ = snapshot()
        say("LATEST_UNITY", "MATCH" if identity[1] == item else "OTHER_LESSON")
    except Stop as exc:
        say("LATEST_UNITY", str(exc))
    except (OSError, ValueError, sqlite3.Error) as exc:
        say("LATEST_UNITY", type(exc).__name__)

    path = SYSTEM/(UNITY + ".d")/"review-v1.py"
    folder = SYSTEM/(REVIEW + ".d")
    say("CONFIG", "COMPACT" if service_matches(folder/"review-compact.py") else
        "ORIGINAL" if service_matches(path) else "OTHER")
    try:
        # Compile bytes only. Do not execute the review program, including the write probe.
        sidecar(path, read(path)[0])
        say("PATCH_SHAPE", "MATCH")
    except Stop as exc:
        say("PATCH_SHAPE", str(exc))
    except (OSError, ValueError, SyntaxError) as exc:
        say("PATCH_SHAPE", type(exc).__name__)
    say("TIMERS_WAITING", sum(prop(t, "SubState") == "waiting" for t in TIMERS))
    require(status == show(REVIEW, *fields), "REVIEW_CHANGED_DURING_CHECK")
    say("INSPECTION_ONLY")


def main():
    args = sys.argv[1:]
    if args[:1] == ["inspect-review"]:
        require(len(args) == 2 and sys.flags.isolated and sys.flags.dont_write_bytecode,
                "USE_ISOLATED_INSPECTION")
        return inspect_review(args[1])
    pinned = (len(args) == 2 and args[0] in ("review-once", "stage-review")
              and re.fullmatch(r"[a-f0-9]{12}:[012]", args[1]))
    if (os.geteuid() != 0 or not sys.flags.isolated
            or not (pinned or args in (["activate"], ["review-once"]))):
        raise Stop("ROOT_ISOLATED_ACTIVATION_ONLY")
    os.umask(0o022)
    with open("/run/nasuraya-arcane-resume.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args[0] == "stage-review":
            stage_review(args[1])
        elif args[0] == "review-once":
            review_once(args[1] if pinned else None)
        else:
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
