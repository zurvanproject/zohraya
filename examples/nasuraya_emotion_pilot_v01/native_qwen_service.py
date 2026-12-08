#!/usr/bin/env python3
"""Discover one existing native Qwen service and make bounded local requests.

No service, package, model, configuration, or memory is modified. Credentials
stay in local process memory and are never included in a result or exception.
"""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.dont_write_bytecode = True
UNIT = "nasuraya-qwen-local.service"
REQUEST_SECONDS = 120
TOTAL_SECONDS = 600
MAX_BYTES = 1_000_000
PROPERTIES = ("LoadState", "ActiveState", "SubState", "MainPID", "ControlGroup")
ENV_OPTIONS = {
    "LLAMA_ARG_HOST": "host", "LLAMA_ARG_PORT": "port",
    "LLAMA_ARG_MODEL": "model", "LLAMA_ARG_ALIAS": "alias",
    "LLAMA_ARG_CTX_SIZE": "context", "LLAMA_API_KEY": "key",
    "LLAMA_ARG_API_KEY_FILE": "key_file", "LLAMA_ARG_SSL_KEY_FILE": "ssl_key",
    "LLAMA_ARG_SSL_CERT_FILE": "ssl_cert", "LLAMA_ARG_MODELS_DIR": "models_dir",
    "LLAMA_ARG_MODELS_PRESET": "models_preset",
}
ARG_OPTIONS = {
    "--host": "host", "--port": "port", "-m": "model", "--model": "model",
    "-a": "alias", "--alias": "alias", "-c": "context", "--ctx-size": "context",
    "--api-key": "key", "--api-key-file": "key_file",
    "--ssl-key-file": "ssl_key", "--ssl-cert-file": "ssl_cert",
    "--models-dir": "models_dir", "--models-preset": "models_preset",
}


class Stop(RuntimeError):
    def __init__(self, kind, message=None, seconds=None):
        super().__init__(message or kind)
        self.kind, self.seconds = kind, seconds


def read_bytes(path, limit=65536):
    with open(path, "rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise Stop("input_limit", "A local metadata source exceeded its size limit")
    return data


def read_text(path, limit=65536):
    return read_bytes(path, limit).decode("utf-8", errors="strict")


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise Stop("invalid_json", "Duplicate JSON key")
            result[key] = value
        return result
    def invalid(_value):
        raise Stop("invalid_json", "Nonfinite JSON number")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid)


def command(argv, timeout=5, limit=32768):
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    data, deadline = bytearray(), time.monotonic() + min(timeout, 5)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not selector.select(left):
                    raise Stop("unit_query_timeout", "The service metadata query timed out")
                block = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
                if len(data) > limit:
                    raise Stop("unit_query_limit", "The service metadata query exceeded its limit")
        process.wait(timeout=max(0.01, deadline - time.monotonic()))
        if process.returncode:
            raise Stop("unit_unavailable", "The existing native service could not be inspected")
        return bytes(data)
    finally:
        if process.poll() is None:
            process.kill()  # Our metadata helper only; never a model-server PID.
        process.wait()
        process.stdout.close()


def unit_info():
    data = command(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
                    "--property=" + ",".join(PROPERTIES)])
    result = dict(line.split("=", 1) for line in data.decode().splitlines() if "=" in line)
    if (result.get("LoadState") != "loaded" or result.get("ActiveState") != "active"
            or result.get("SubState") != "running"):
        raise Stop("unit_not_running", "The existing native service is not active and running")
    group = result.get("ControlGroup", "")
    if not valid_group(group) or not group.endswith("/" + UNIT):
        raise Stop("unit_group_unverified", "The native service control group is not verified")
    return result


def valid_group(value):
    return bool(isinstance(value, str) and value.startswith("/") and
                all(re.fullmatch(r"[A-Za-z0-9_.@:-]+", part) and part not in {".", ".."}
                    for part in value[1:].split("/")))


def inside_group(value, parent):
    return valid_group(value) and valid_group(parent) and (value == parent or value.startswith(parent + "/"))


def process_info(pid):
    base = Path("/proc") / str(int(pid))
    fields = read_text(base / "stat", 4096).rsplit(")", 1)[1].split()
    groups = [line.split(":", 2)[2] for line in read_text(base / "cgroup", 8192).splitlines()
              if line.startswith("0::")]
    if len(groups) != 1 or not valid_group(groups[0]):
        raise Stop("process_group_unverified", "The runner control group is not verified")
    exe = base / "exe"
    info = os.stat(exe)
    return {"pid": int(pid), "start_ticks": int(fields[19]), "cgroup": groups[0],
            "comm": read_text(base / "comm", 80).strip(),
            "exe_base": Path(os.readlink(exe)).name,
            "exe_device": info.st_dev, "exe_inode": info.st_ino}


def select_runner(unit):
    pid = int(unit.get("MainPID", "0"))
    candidates = {pid} if pid > 0 else set()
    members = Path("/sys/fs/cgroup") / unit["ControlGroup"].lstrip("/") / "cgroup.procs"
    if members.is_file():
        raw = read_text(members, 8192).split()
        if len(raw) > 64:
            raise Stop("process_limit", "The native unit has too many processes for this bounded check")
        candidates.update(int(value) for value in raw)
    found = []
    for candidate in sorted(candidates):
        try:
            info = process_info(candidate)
        except (FileNotFoundError, ProcessLookupError):
            continue
        if (info["comm"] == "llama-server" and info["exe_base"] == "llama-server"
                and inside_group(info["cgroup"], unit["ControlGroup"])):
            found.append(info)
    if len(found) != 1:
        raise Stop("runner_ambiguous", "Expected exactly one llama-server in the identified native service")
    if os.stat("/proc/self/ns/net").st_ino != os.stat(f"/proc/{found[0]['pid']}/ns/net").st_ino:
        raise Stop("network_namespace_mismatch", "The native runner is in a different network namespace")
    return found[0]


def selected_options(argv, environ):
    result = {target: environ[key] for key, target in ENV_OPTIONS.items() if key in environ}
    index = 1
    while index < len(argv):
        token = argv[index]
        flag, equals, attached = token.partition("=")
        if flag in ARG_OPTIONS:
            if equals:
                value = attached
            elif index + 1 < len(argv):
                index += 1
                value = argv[index]
            else:
                raise Stop("incomplete_option", "A selected native server option has no value")
            result[ARG_OPTIONS[flag]] = value
        index += 1
    return result


def process_options(pid):
    root = Path("/proc") / str(pid)
    argv = [part.decode("utf-8", errors="strict") for part in read_bytes(root / "cmdline", 262144).split(b"\0") if part]
    environ = {}
    for item in read_bytes(root / "environ", 262144).split(b"\0"):
        key, separator, value = item.partition(b"=")
        if separator and key.decode("ascii", errors="ignore") in ENV_OPTIONS:
            environ[key.decode("ascii")] = value.decode("utf-8", errors="strict")
    return selected_options(argv, environ)


def socket_records(pid):
    inodes = set()
    with os.scandir(f"/proc/{pid}/fd") as entries:
        for number, entry in enumerate(entries):
            if number >= 4096:
                raise Stop("socket_limit", "The runner file descriptor limit was exceeded")
            try:
                target = os.readlink(entry.path)
            except FileNotFoundError:
                continue
            match = re.fullmatch(r"socket:\[([0-9]+)\]", target)
            if match:
                inodes.add(match.group(1))
    result = []
    for family in ("tcp", "tcp6"):
        path = Path("/proc") / str(pid) / "net" / family
        if not path.exists():
            continue
        for line in read_text(path, MAX_BYTES).splitlines()[1:]:
            fields = line.split()
            if len(fields) < 10:
                raise Stop("socket_table_invalid", "The kernel socket table could not be parsed")
            if fields[9] not in inodes and fields[3] != "0A":
                continue
            host_hex, port_hex = fields[1].split(":")
            raw = b"".join(int(host_hex[i:i + 8], 16).to_bytes(4, sys.byteorder)
                           for i in range(0, len(host_hex), 8))
            host = str(ipaddress.ip_address(raw))
            result.append({"host": host, "port": int(port_hex, 16), "state": fields[3],
                           "inode": fields[9], "family": family, "owned": fields[9] in inodes})
    return result


def select_endpoint(records, configured_port=None):
    listeners = [record for record in records if record["state"] == "0A" and record.get("owned", True)]
    if configured_port is not None:
        if not re.fullmatch(r"[0-9]{1,5}", str(configured_port)) or not 1 <= int(configured_port) <= 65535:
            raise Stop("configured_port_invalid", "The native server port option is invalid")
        listeners = [record for record in listeners if record["port"] == int(configured_port)]
    if not listeners or len({record["port"] for record in listeners}) != 1:
        raise Stop("listener_ambiguous", "An unambiguous runner-owned listening port was not found")
    local = [record for record in listeners if ipaddress.ip_address(record["host"]).is_loopback
             or ipaddress.ip_address(record["host"]).is_unspecified]
    if not local:
        raise Stop("no_loopback_route", "The verified listener does not offer a local loopback route")
    selected = sorted(local, key=lambda record: (record["family"] != "tcp", record["host"]))[0]
    # A second process can share a port with SO_REUSEPORT. Do not send its socket
    # a credential merely because this runner also owns a socket on that port.
    for record in records:
        if record["state"] != "0A" or record.get("owned", True) or record["port"] != selected["port"]:
            continue
        address = ipaddress.ip_address(record["host"])
        if address.is_loopback or address.is_unspecified:
            raise Stop("listener_owner_ambiguous", "Another process also has a local listener on the selected port")
    host = selected["host"]
    if ipaddress.ip_address(host).is_unspecified:
        host = "127.0.0.1" if selected["family"] == "tcp" else "::1"
    endpoint = ("[" + host + "]") if ":" in host else host
    return "http://" + endpoint + ":" + str(selected["port"]), selected


def auth_key(options, pid):
    configured = bool(options.get("key") or options.get("key_file"))
    value, source = "", "none"
    if options.get("key"):
        value, source = options["key"].split(",", 1)[0].strip(), "process_option"
    elif options.get("key_file"):
        original = Path(options["key_file"])
        root = Path("/proc") / str(pid)
        path = root / "root" / str(original).lstrip("/") if original.is_absolute() else root / "cwd" / original
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Stop("key_file_invalid", "The configured API key source is not a regular file")
            data = handle.read(16385)
        if len(data) > 16384:
            raise Stop("key_file_limit", "The configured API key source exceeds its size limit")
        rows = [line.strip() for line in data.decode("ascii", errors="strict").splitlines()
                if line.strip() and not line.lstrip().startswith("#")]
        value, source = (rows[0] if rows else ""), "configured_file"
    if configured and not re.fullmatch(r"[\x21-\x7e]{1,8192}", value):
        raise Stop("auth_unavailable", "The configured local API credential could not be used safely")
    return value, source


def clean_label(value, basename=False):
    if not isinstance(value, str):
        return None
    if basename:
        value = Path(value).name
    if not value or len(value) > 512 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    return value


def verify_config(config):
    current = process_info(config["pid"])
    if any(current[key] != config[key] for key in ("pid", "start_ticks", "cgroup", "exe_device", "exe_inode")):
        raise Stop("runner_identity_changed", "The native runner identity changed during this attempt")
    if (current["comm"] != "llama-server" or current["exe_base"] != "llama-server"
            or not inside_group(current["cgroup"], config["unit_group"])):
        raise Stop("runner_identity_changed", "The native runner is no longer the verified service process")
    if os.stat("/proc/self/ns/net").st_ino != os.stat(f"/proc/{config['pid']}/ns/net").st_ino:
        raise Stop("network_namespace_mismatch", "The runner network namespace changed")
    base, selected = select_endpoint(socket_records(config["pid"]), config["port"])
    if base != config["base_url"] or selected["inode"] != config["socket_inode"]:
        raise Stop("listener_identity_changed", "The native listener changed during this attempt")
    return True


def discover():
    unit = unit_info()
    runner = select_runner(unit)
    options = process_options(runner["pid"])
    if options.get("ssl_key") or options.get("ssl_cert"):
        raise Stop("native_tls_requires_review", "The existing native listener uses TLS; this local HTTP adapter will not bypass it")
    if options.get("models_dir") or options.get("models_preset"):
        raise Stop("router_mode_requires_review", "The service is configured as a model router rather than one fixed loaded model")
    records = socket_records(runner["pid"])
    base, selected = select_endpoint(records, options.get("port"))
    # Avoid adding the experiment while an observed client connection is active.
    active = sum(record.get("owned", True) and record["port"] == selected["port"] and record["state"] in {"01", "02", "03"}
                 for record in records)
    if active:
        raise Stop("native_service_busy", "The native service has an active client connection; no inference was submitted")
    key, source = auth_key(options, runner["pid"])
    config = {**runner, "unit_group": unit["ControlGroup"], "base_url": base,
              "port": selected["port"], "socket_inode": selected["inode"], "api_key": key}
    verify_config(config)
    info = {"unit": UNIT, "pid": runner["pid"], "start_ticks": runner["start_ticks"],
            "base_url": base, "model_file_basename": clean_label(options.get("model"), basename=True),
            "alias": clean_label(options.get("alias")), "auth_configured": bool(key),
            "auth_source": source, "owned_listener": True, "active_connections_at_discovery": active,
            "context_option": int(options["context"]) if re.fullmatch(r"[0-9]{1,8}", options.get("context", "")) else None}
    reject_secret(info, key)
    return info, config


def reject_secret(value, secret):
    if not secret:
        return
    if isinstance(value, str) and secret in value:
        raise Stop("credential_echo_rejected", "A response contained the local credential and was discarded")
    if isinstance(value, dict):
        for key, item in value.items():
            reject_secret(key, secret)
            reject_secret(item, secret)
    elif isinstance(value, list):
        for item in value:
            reject_secret(item, secret)


def filter_response(route, value):
    if not isinstance(value, dict) or value.get("error"):
        raise Stop("native_api_error", "The local API returned an error or an invalid response envelope")
    if route == "/health":
        status_value = value.get("status")
        return {"status": status_value if status_value in {"ok", "loading", "error", "no slot available"} else "unknown"}
    if route == "/v1/models":
        models = value.get("data")
        if not isinstance(models, list) or not 1 <= len(models) <= 16:
            raise Stop("invalid_model_metadata", "The native model list is missing or malformed")
        result = []
        for model in models:
            if not isinstance(model, dict) or clean_label(model.get("id")) is None:
                raise Stop("invalid_model_metadata", "The native model identifier is missing or malformed")
            meta = model.get("meta") if isinstance(model.get("meta"), dict) else {}
            result.append({"id": model["id"], "object": "model",
                           "meta": {key: meta[key] for key in ("n_ctx_train", "n_embd", "n_params", "size")
                                    if type(meta.get(key)) is int and meta[key] >= 0}})
        return {"data": result}
    if route != "/v1/chat/completions":
        raise Stop("unsupported_route", "The route is outside this fixed experiment")
    choices = value.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise Stop("invalid_chat_response", "Expected exactly one native completion")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise Stop("invalid_chat_response", "The native completion has no text content")
    if len(message["content"]) > 65536 or clean_label(value.get("model")) is None:
        raise Stop("invalid_chat_response", "The native completion model or text is invalid")
    reason = choice.get("finish_reason")
    reason = reason if reason in {"stop", "length", "tool_calls", "content_filter"} else "unknown"
    usage = value.get("usage") if isinstance(value.get("usage"), dict) else {}
    thoughts = [message.get("reasoning_content", ""), message.get("reasoning", "")]
    return {"model": value["model"], "choices": [{"index": 0, "finish_reason": reason,
            "message": {"content": message["content"]},
            "tool_calls_present": bool(message.get("tool_calls") or message.get("function_call"))}],
            "usage": {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                      if type(usage.get(key)) is int and usage[key] >= 0},
            "reasoning_characters": sum(len(item) for item in thoughts if isinstance(item, str))}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Stop("redirect_rejected", "Local model redirects are not accepted")


def http_worker():
    try:
        incoming = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(incoming) > MAX_BYTES:
            raise Stop("request_limit", "The worker request exceeded its size limit")
        spec = strict_json(incoming)
        config, route, payload = spec["config"], spec["route"], spec.get("payload")
        if route not in {"/health", "/v1/models", "/v1/chat/completions"}:
            raise Stop("unsupported_route", "Only the three fixed native API routes are allowed")
        endpoint = urllib.parse.urlsplit(config["base_url"])
        if (endpoint.scheme != "http" or not endpoint.hostname or endpoint.username or endpoint.password
                or endpoint.path or endpoint.query or endpoint.fragment or not endpoint.port
                or not ipaddress.ip_address(endpoint.hostname).is_loopback):
            raise Stop("endpoint_rejected", "Only a verified local loopback endpoint is allowed")
        verify_config(config)
        if route == "/v1/chat/completions":
            if (not isinstance(payload, dict) or payload.get("stream") is not False
                    or type(payload.get("max_tokens")) is not int or not 1 <= payload["max_tokens"] <= 256
                    or clean_label(payload.get("model")) is None or "tools" in payload):
                raise Stop("request_rejected", "The native inference request exceeds the experiment bounds")
        elif payload is not None:
            raise Stop("request_rejected", "Metadata routes are read-only GET requests")
        headers = {"Content-Type": "application/json", "Connection": "close"}
        secret = config.get("api_key", "")
        if secret and route != "/health":
            headers["Authorization"] = "Bearer " + secret
        body = None if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        request = urllib.request.Request(config["base_url"] + route, data=body, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(request, timeout=min(REQUEST_SECONDS, max(0.01, float(spec["timeout"])))) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise Stop("response_limit", "The local API response exceeded its size limit")
        value = strict_json(data)
        reject_secret(value, secret)
        result = {"ok": True, "response": filter_response(route, value)}
    except urllib.error.HTTPError as exc:
        # Error bodies can echo request headers or server configuration. Drop them.
        result = {"ok": False, "kind": "http_error", "http_status": exc.code,
                  "error": "Local API HTTP status " + str(exc.code)}
    except Stop as exc:
        result = {"ok": False, "kind": exc.kind, "error": str(exc)}
    except Exception:
        result = {"ok": False, "kind": "local_request_failed",
                  "error": "The bounded local request could not be completed; no raw server details were retained"}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


class Transport:
    def __init__(self, out, report, save, config):
        self.out, self.report, self.save, self.config = out, report, save, config
        self.deadline = time.monotonic() + TOTAL_SECONDS
        self.inference_calls = 0

    def request(self, route, payload=None, stage="metadata", timeout=REQUEST_SECONDS):
        if route not in {"/health", "/v1/models", "/v1/chat/completions"}:
            raise Stop("unsupported_route", "The route is outside this experiment")
        if route == "/v1/chat/completions":
            self.inference_calls += 1
            if self.inference_calls > 16:
                raise Stop("call_budget", "The 16-call inference limit was reached")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Stop("total_deadline", "The 600-second native request budget was reached")
        limit = min(float(timeout), REQUEST_SECONDS, remaining)
        self.report["current_stage"] = stage
        self.report["last_transport"] = {"stage": stage, "route": route,
                                         "budget_seconds": round(limit, 3), "status": "running"}
        self.save()
        print("STAGE=" + stage, flush=True)
        cmd = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--http-worker"]
        process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   cwd=str(self.out))
        raw = json.dumps({"config": self.config, "route": route, "payload": payload,
                          "timeout": limit}, ensure_ascii=False, allow_nan=False).encode()
        started = time.monotonic()
        first = True
        try:
            while True:
                left = started + limit - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(cmd, limit)
                try:
                    stdout, _stderr = process.communicate(input=raw if first else None, timeout=min(20, left))
                    break
                except subprocess.TimeoutExpired:
                    first = False
                    if time.monotonic() >= started + limit:
                        raise
                    print(f"WAITING={stage}; seconds={int(time.monotonic() - started)}", flush=True)
        except BaseException as exc:
            process.kill()  # Only the short-lived HTTP helper created above.
            process.communicate()
            if isinstance(exc, subprocess.TimeoutExpired):
                elapsed = round(time.monotonic() - started, 4)
                self.report["last_transport"].update(status="client_deadline", seconds=elapsed)
                self.save()
                raise Stop("client_deadline", "No complete native response within the request deadline", elapsed) from exc
            raise
        elapsed = round(time.monotonic() - started, 4)
        self.report["last_transport"].update(seconds=elapsed, status="worker_returned")
        self.save()
        if process.returncode or len(stdout) > MAX_BYTES + 10000:
            raise Stop("worker_failed", "The bounded local HTTP worker failed", elapsed)
        result = strict_json(stdout)
        if not result.get("ok"):
            self.report["last_transport"].update(status="error", error_type=result.get("kind"))
            self.save()
            failure = Stop(result.get("kind", "transport_error"), result.get("error", "Local request failed"), elapsed)
            status_code = result.get("http_status")
            if type(status_code) is int and 100 <= status_code <= 599:
                failure.http_status = status_code
            raise failure
        self.report["last_transport"]["status"] = "completed"
        self.save()
        return result["response"], elapsed


if __name__ == "__main__":
    if sys.argv[1:] == ["--http-worker"]:
        raise SystemExit(http_worker())
    raise SystemExit("Use the native_qwen_resume.py entry point")
