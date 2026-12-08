#!/usr/bin/env python3
"""Passive local Ollama diagnostics. No inference, installation, or state writes."""
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
import time
import urllib.request

sys.dont_write_bytecode = True
PROPERTIES = ("ActiveState", "SubState", "MainPID", "NRestarts", "Result", "ExecMainStatus",
              "MemoryCurrent", "MemoryPeak", "MemoryMax", "MemoryHigh", "CPUQuotaPerSecUSec", "ControlGroup")
PROCESS_NAMES = {"ollama", "llama-server", "ollama_llama_server", "ollama_llama_se"}
LOG_LABELS = {
    "runner_start": ("starting llama-server",),
    "model_load": ("loading model via llama-server",),
    "runner_wait": ("waiting for llama-server to start responding", "waiting for llama-server to become available"),
    "runner_terminated": ("llama-server terminated",),
    "runner_missing": ("llama-server process no longer running",),
    "load_canceled": ("client connection closed before llama-server finished loading, aborting load",),
    "chat_canceled": ("aborting chat request due to client closing the connection",),
    "chat_error": ("llama-server chat error",),
}
ERROR_LABELS = {
    "illegal_instruction": r"illegal instruction|\bsigill\b",
    "out_of_memory": r"out[- ]of[- ]memory|cannot allocate memory|not enough memory|insufficient memory",
    "permission_denied": r"permission denied|operation not permitted",
    "file_missing": r"no such file or directory|file not found",
    "invalid_model": r"invalid (?:model|gguf|magic)|unsupported model",
    "signal_killed": r"signal:\s*killed|\bsigkill\b|killed by signal 9\b",
}


class DiagnosticDeadline(Exception):
    pass


def emit(label, value):
    print(label + "=" + json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False), flush=True)


def read(path, limit=65536):
    with open(path, "rb") as handle:
        value = handle.read(limit + 1)
    if len(value) > limit:
        raise ValueError("read_limit")
    return value.decode("utf-8", errors="replace")


def number(value):
    value = str(value).strip()
    return int(value) if re.fullmatch(r"[0-9]{1,20}", value) else value if value in {"max", "infinity"} else None


def command(argv, limit=131072, timeout=5):
    try:
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    except OSError:
        return "unavailable", b""
    output, deadline, status = bytearray(), time.monotonic() + min(timeout, 6), "ok"
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    status = "timeout"; break
                chunk = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(output)))
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > limit:
                    status = "output_limit"; break
        if status == "ok":
            process.wait(timeout=max(0.01, deadline - time.monotonic()))
            if process.returncode:
                status = "nonzero_exit"
    except subprocess.TimeoutExpired:
        status = "timeout"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        process.stdout.close()
    return status, bytes(output) if status == "ok" else b""


def service():
    status, data = command(["/usr/bin/systemctl", "show", "ollama.service", "--no-pager",
                            "--property=" + ",".join(PROPERTIES)])
    raw = dict(line.split("=", 1) for line in data.decode(errors="replace").splitlines() if "=" in line)
    result = {"query": status, "counters": "cumulative"}
    for key in PROPERTIES[:-1]:
        value = raw.get(key, "")
        if key in {"ActiveState", "SubState", "Result"}:
            result[key] = value if re.fullmatch(r"[a-z][a-z-]{0,31}", value) else None
        elif key == "CPUQuotaPerSecUSec":
            result[key] = value if re.fullmatch(r"(?:infinity|[0-9.]+(?:us|ms|s|min|h|µs)?)", value) else None
        else:
            result[key] = number(value)
    return result, raw.get("ControlGroup", "")


def cgroup(value):
    parts = value.split("/")[1:] if value.startswith("/") else []
    if not parts or any(not re.fullmatch(r"[A-Za-z0-9_.@:-]+", p) or p in {".", ".."} for p in parts):
        return {"query": "path_unavailable"}
    path = Path("/sys/fs/cgroup").joinpath(*parts)
    if any(p.is_symlink() for p in [path, *path.parents]):
        return {"query": "symlink_rejected"}
    result = {"query": "read", "counters": "cumulative"}
    for name in ("cpu.max", "cpu.stat", "memory.max", "memory.current", "memory.events", "cpu.pressure", "memory.pressure", "io.pressure"):
        file = path / name
        try:
            if file.is_symlink():
                raise ValueError("symlink")
            text = read(file, 8192)
            if name == "cpu.max":
                result[name] = [number(x) for x in text.split()[:2]]
            elif name in {"memory.max", "memory.current"}:
                result[name] = number(text)
            elif name.endswith(".pressure"):
                result[name] = {m.group(1): float(m.group(2)) for m in re.finditer(r"^(some|full) avg10=([0-9.]{1,20})\b", text, re.M)}
            else:
                allowed = {"usage_usec", "nr_periods", "nr_throttled", "throttled_usec", "low", "high", "max", "oom", "oom_kill", "oom_group_kill"}
                result[name] = {row[0]: number(row[1]) for line in text.splitlines() if len(row := line.split()) == 2 and row[0] in allowed}
        except (OSError, ValueError):
            result[name] = "unavailable"
    return result


def cpu_memory():
    result = {"cpu_count": os.cpu_count()}
    try:
        cpu = read("/proc/cpuinfo", 262144)
        model = re.search(r"^model name\s*:\s*(.+)$", cpu, re.M)
        result["cpu_model"] = re.sub(r"[^A-Za-z0-9 .()_@+:/-]", "?", model.group(1))[:100] if model else None
        flags = re.search(r"^flags\s*:\s*(.+)$", cpu, re.M)
        result["flags"] = sorted(set((flags.group(1) if flags else "").split()) & {"avx", "avx2", "avx512f", "fma", "f16c", "sse4_2"})
        result["load"] = [round(x, 2) for x in os.getloadavg() if math.isfinite(x)]
        keys = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree", "Dirty", "Writeback"}
        result["mem_kib"] = {key: int(value.split()[0]) for line in read("/proc/meminfo").splitlines()
                             if ":" in line for key, value in [line.split(":", 1)] if key in keys}
    except (OSError, ValueError):
        result["query"] = "partial"
    return result


def processes():
    found, scanned, status = [], 0, "ok"
    try:
        ticks, page_kib = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE") // 1024
        uptime = float(read("/proc/uptime", 100).split()[0])
        with os.scandir("/proc") as entries:
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                scanned += 1
                if scanned > 4096 or len(found) >= 16:
                    status = "scan_limit"; break
                try:
                    base = Path(entry.path)
                    name = read(base / "comm", 80).strip()
                    if name not in PROCESS_NAMES:
                        continue
                    fields = read(base / "stat", 4096).rsplit(")", 1)[1].split()
                    try:
                        wchan = read(base / "wchan", 128).strip()
                    except OSError:
                        wchan = "unavailable"
                    found.append({"pid": int(entry.name), "ppid": int(fields[1]), "name": name,
                                  "state": fields[0] if fields[0] in "RSDZTtXxKWPI" else "?",
                                  "rss_kib": int(fields[21]) * page_kib,
                                  "cpu_s": round((int(fields[11]) + int(fields[12])) / ticks, 1),
                                  "elapsed_s": round(max(0, uptime - int(fields[19]) / ticks), 1),
                                  "wchan": wchan if re.fullmatch(r"[A-Za-z0-9_]{1,80}", wchan) else "unknown"})
                except (OSError, ValueError, IndexError):
                    continue
    except (OSError, ValueError):
        status = "unavailable"
    return {"query": status, "scanned": min(scanned, 4096), "items": found}


def api_ps_worker():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError("redirect")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open("http://127.0.0.1:11434/api/ps", timeout=4) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("limit")
        models = json.loads(raw)["models"]
        items = []
        for model in models[:8]:
            name, digest = model.get("name", ""), model.get("digest", "")
            items.append({"name": name if re.fullmatch(r"[A-Za-z0-9_./:@+-]{1,160}", name) else "unknown",
                          "digest": digest if re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest) else None,
                          **{k: number(model.get(k)) for k in ("size", "size_vram", "context_length")}})
        return {"query": "ok", "items": items}
    except Exception:
        return {"query": "unavailable", "items": []}


def log_fields(text):
    fields, position = {}, 0
    pattern = re.compile(r'([A-Za-z_][A-Za-z0-9_.-]*)=("(?:\\.|[^"\\])*"|[^\s"]+)')
    while position < len(text):
        if text[position].isspace():
            position += 1; continue
        match = pattern.match(text, position)
        if not match or match.group(1) in fields:
            return {}
        key, value = match.groups()
        fields[key] = json.loads(value) if value.startswith('"') else value
        position = match.end()
        if position < len(text) and not text[position].isspace():
            return {}
    return fields


def classify_journal(data, status="ok"):
    result = {"query": status, "window": "last_2h_up_to_400", "exhaustive": False, "rows": 0, "parsed_msg": 0, "error_rows": 0, "events": []}
    events = {}
    for line in data.splitlines()[:400] if status == "ok" else []:
        result["rows"] += 1
        try:
            row = json.loads(line); raw = row.get("MESSAGE", "")
            if not isinstance(raw, str):
                continue
            fields = log_fields(raw)
            message = fields.get("msg", "")
            if message:
                result["parsed_msg"] += 1
            label = next((key for key, phrases in LOG_LABELS.items() if message.lower() in phrases), None)
            if re.fullmatch(r"llama-server started in [0-9]+(?:\.[0-9]+)? seconds", message.lower()):
                label = "runner_ready"
            if fields.get("level") == "ERROR":
                result["error_rows"] += 1
                if label is None:
                    label = "other_error"
            if not fields and re.match(r"^llama_model_load: error loading model(?:[:\s]|$)", raw):
                label = "load_failure"
            if label:
                stamp = int(row["__REALTIME_TIMESTAMP"])
                dt.datetime.fromtimestamp(stamp / 1e6, dt.timezone.utc)
                labels = [label]
                if label in {"runner_terminated", "runner_missing", "chat_error", "model_load", "runner_wait"}:
                    error = fields.get("error", "").lower()
                    labels.extend(key for key, pattern in ERROR_LABELS.items() if re.search(pattern, error))
                    if label in {"model_load", "runner_wait", "runner_terminated"} and re.search(r"timed out|timeout|context deadline exceeded", error):
                        labels.append("load_timeout")
                for key in labels:
                    event = events.setdefault(key, {"label": key, "count": 0, "last_us": 0})
                    event["count"] += 1; event["last_us"] = max(event["last_us"], stamp)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    for event in sorted(events.values(), key=lambda x: x["last_us"], reverse=True)[:12]:
        stamp = event.pop("last_us")
        event["last_utc"] = dt.datetime.fromtimestamp(stamp / 1e6, dt.timezone.utc).isoformat(timespec="seconds")
        result["events"].append(event)
    return result


def main():
    if sys.argv[1:] == ["--api-ps"]:
        print(json.dumps(api_ps_worker(), separators=(",", ":"))); return
    def deadline(signum, frame):
        raise DiagnosticDeadline("diagnostic_deadline")
    signal.signal(signal.SIGALRM, deadline); signal.alarm(28)
    emit("MODE", {"mode": "passive", "inference": False, "writes": False, "utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    try:
        unit, group = service(); emit("SERVICE", unit)
        emit("CGROUP", cgroup(group)); emit("HOST", cpu_memory()); emit("PROCESSES", processes())
        status, data = command([sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--api-ps"], limit=16384)
        emit("LOADED", json.loads(data) if status == "ok" else {"query": status})
        status, data = command(["/usr/bin/journalctl", "-u", "ollama.service", "--since=-2h", "-n", "400", "--no-pager", "-o", "json",
                                "--output-fields=MESSAGE,__REALTIME_TIMESTAMP"], limit=524288)
        emit("LOG_EVENTS", classify_journal(data, status))
        emit("END", {"status": "data_collected", "health_conclusion": "not_assessed"})
    except DiagnosticDeadline:
        emit("END", {"status": "deadline_partial", "health_conclusion": "not_assessed"})
    except Exception:
        emit("END", {"status": "collector_error", "health_conclusion": "not_assessed"})
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
