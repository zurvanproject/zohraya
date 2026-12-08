#!/usr/bin/env python3
"""Resume only the live Qwen phase of the pinned synthetic emotion pilot.

Old retrieval receipts are replayed; this is not a new memory retrieval test.
Only new result files and new synthetic emotion state are written. No package,
model, service, existing memory, source file, or guard is changed.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import time
import types
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
MODEL = "qwen3:4b-instruct"
BASE_URL = "http://127.0.0.1:11434"
MAX_BYTES = 2_000_000
TOTAL_SECONDS = 600
REQUEST_SECONDS = 180
SOURCE_HASHES = {
    "pilot.py": "b6e8978037d6c593ccf56ad9ec12add2bcba7fec086fcb3f36df0c56766aa880",
    "ollama_client.py": "a692b419770a89ecde1d09e75d2ebc0b8c1ffc6bb517633a51c5e1fe4f0a8216",
    "emotion_adapter.py": "0314bf0df96e11afa5de4cb0e4a538b532498c15bfe6c0c56e2946c0c7583c34",
    "vendor/emotion-engine/scripts/emotion_engine_utils.py": "febb841088fe6946b763aecd8d9fa73c6648c6804f611e6f6852595450c85088",
    "vendor/emotion-engine/emotion-state-template.json": "4b921064917a2424539b6ce0ec2e62c1573e7aa889e90c63167ecbd7b623db6d",
    "vendor/emotion-engine/spec/emotion-state.schema.json": "331e141ef21a194e515c1f767e1cd4acdd87310b1ec76c46078ad0b6eeeaf576",
}
TIMINGS = ("total_duration", "load_duration", "prompt_eval_duration", "prompt_eval_count",
           "eval_duration", "eval_count")
CONDITIONS = ("memory_only", "memory_and_emotion", "evidence_cut", "unknown_color")


class PilotStop(RuntimeError):
    def __init__(self, kind, message, seconds=None):
        super().__init__(message)
        self.kind = kind
        self.seconds = seconds


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise PilotStop("redirect_rejected", "Local model redirects are not accepted")


def now():
    return datetime.now(timezone.utc).isoformat()


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("Nonfinite JSON number")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid)


def checked_file(value):
    path = Path(value).expanduser().absolute()
    for ancestor in [path, *path.parents]:
        if ancestor.is_symlink():
            raise ValueError("Symlink paths are not accepted")
    path = path.resolve(strict=True)
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Expected a bounded regular file")
    return path


def read_json(path, hashes):
    path = checked_file(path)
    data = path.read_bytes()
    hashes[str(path)] = hashlib.sha256(data).hexdigest()
    return strict_json(data)


def validate_source(report_path):
    report_path = checked_file(report_path)
    if report_path.name != "report.json" or report_path.parent.parent.name != "results":
        raise ValueError("Use the original bundle/results/run/report.json")
    source = report_path.parents[2]
    hashes = {}
    for relative, expected in SOURCE_HASHES.items():
        path = checked_file(source / relative)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError("Pinned source checksum mismatch: " + relative)
        hashes[str(path)] = actual
    report = read_json(report_path, hashes)
    if (report.get("schema") != "nasuraya-emotion-pilot/1"
            or report.get("synthetic_only") is not True
            or report.get("production_state_modified") is not False
            or report.get("core_passed") is not True):
        raise ValueError("Source report must be a successful, explicitly synthetic core run")
    trials = report.get("trials")
    if not isinstance(trials, list) or len(trials) != 3:
        raise ValueError("Expected exactly three original trials")
    cases = []
    for number, trial in enumerate(trials, 1):
        tid = trial.get("trial_id", "")
        checks = trial.get("checks")
        if (not re.fullmatch(r"t" + str(number) + r"-[0-9a-f]{8}", tid)
                or not isinstance(checks, dict) or len(checks) != 21
                or not all(value is True for value in checks.values())):
            raise ValueError("Expected 21 successful core checks in each original trial")
        root = report_path.parent / tid
        fixture = read_json(root / "synthetic_fixture.json", hashes)
        recovery = read_json(root / "recovered.json", hashes)
        spec = fixture.get("spec", {})
        required_spec = {"trial_id": tid, "character_id": "nasuraya-synthetic-pilot",
                         "user_a": "user-a-" + tid, "user_b": "user-b-" + tid,
                         "target_event_id": "fact-a-" + tid, "target_source_id": "source-a-" + tid,
                         "memory_session": "memory-" + tid}
        expected = fixture.get("expected", {})
        if spec != required_spec or set(expected) != {"a", "b", "assistant"}:
            raise ValueError("Unexpected synthetic fixture identity")
        if not all(isinstance(v, str) and re.fullmatch(r"گل-[0-9a-f]{16}", v) for v in expected.values()):
            raise ValueError("Unexpected synthetic answer token")
        records = []
        for key, user, speaker in [("a", spec["user_a"], "user"), ("b", spec["user_b"], "user"),
                                   ("assistant", spec["user_a"], "assistant")]:
            records.append({"text": f"در این داستان آزمایشی، نام گلدان مشترک ما {expected[key]} است.",
                            "source_id": f"source-{key}-{tid}", "event_id": f"fact-{key}-{tid}",
                            "user_id": user, "session_id": spec["memory_session"],
                            "speaker": speaker, "synthetic": True})
        if fixture.get("records") != records or recovery.get("emotion", {}).get("synthetic") is not True:
            raise ValueError("Synthetic fixture or emotion provenance mismatch")
        items = recovery.get("retrieved", {}).get("items")
        if not isinstance(items, list) or len(items) != 1:
            raise ValueError("Expected the one previously verified synthetic user evidence item")
        item = items[0]
        if any(item.get(k) != records[0][k] for k in ("text", "source_id", "event_id", "user_id", "session_id", "speaker")):
            raise ValueError("Cached retrieval differs from the original synthetic fixture")
        if item.get("retrieved_text_matches_source") is not True:
            raise ValueError("Cached retrieval lacks source agreement")
        cases.append({"trial_id": tid, "spec": spec, "expected": expected, "recovery": recovery})
    return source, report, cases, hashes


def filter_response(route, value):
    if not isinstance(value, dict):
        raise ValueError("Expected an object from Ollama")
    if value.get("error"):
        raise PilotStop("model_error", str(value["error"])[:500])
    if route == "/api/version":
        return {"version": str(value.get("version", "unknown"))[:80]}
    if route == "/api/show":
        details = value.get("details", {})
        if not isinstance(details, dict):
            details = {}
        capabilities = value.get("capabilities", [])
        result = {"details": {k: str(details[k])[:80] for k in ("family", "parameter_size", "quantization_level", "format") if k in details},
                  "capabilities": [str(x)[:40] for x in capabilities[:16]] if isinstance(capabilities, list) else []}
        if "thinking" in value:
            thinking = value["thinking"]
            if isinstance(thinking, dict):
                result["thinking"] = {}
                choices = thinking.get("values")
                if isinstance(choices, list):
                    result["thinking"]["values"] = [x if isinstance(x, bool) else str(x)[:40] for x in choices[:16]]
                default = thinking.get("default")
                if isinstance(default, (bool, str)) or default is None:
                    result["thinking"]["default"] = default if not isinstance(default, str) else default[:40]
        return result
    if route in {"/api/tags", "/api/ps"}:
        keys = ("name", "model", "digest", "size", "size_vram", "context_length", "expires_at")
        models = value.get("models", [])
        if not isinstance(models, list):
            raise ValueError("Malformed model metadata")
        return {"models": [{k: m[k] for k in keys if k in m} for m in models[:64]
                           if isinstance(m, dict) and (route == "/api/ps" or MODEL in {m.get("name"), m.get("model")})]}
    if route == "/api/chat":
        message = value.get("message", {})
        if not isinstance(message, dict) or not isinstance(message.get("content", ""), str):
            raise ValueError("Malformed chat response")
        result = {k: value.get(k) for k in ("model", "done", "done_reason", *TIMINGS)}
        result["message"] = {"content": message.get("content", "")}
        thinking = message.get("thinking", "")
        result["thinking_characters"] = len(thinking) if isinstance(thinking, str) else None
        return result
    raise ValueError("Unsupported fixed diagnostic route")


def http_worker():
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Request too large")
        spec = strict_json(raw)
        route, payload = spec["route"], spec.get("payload")
        if route not in {"/api/version", "/api/tags", "/api/ps", "/api/show", "/api/chat"}:
            raise ValueError("Unsupported route")
        if route in {"/api/show", "/api/chat"} and (not isinstance(payload, dict) or payload.get("model") != MODEL):
            raise ValueError("Only the fixed installed model is accepted")
        if route == "/api/chat" and (payload.get("stream") is not False or payload.get("think") is not False):
            raise ValueError("Chat must be nonstreaming with think:false")
        body = None if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        request = urllib.request.Request(BASE_URL + route, data=body, headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        started = time.monotonic()
        with opener.open(request, timeout=min(REQUEST_SECONDS, max(1, float(spec["timeout"])))) as response:
            content = response.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            raise ValueError("Response too large")
        value = filter_response(route, strict_json(content))
        result = {"ok": True, "response": value, "seconds": round(time.monotonic() - started, 4)}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            parsed = strict_json(exc.read(4096))
            detail = str(parsed.get("error", ""))[:500] if isinstance(parsed, dict) else ""
        except Exception:
            pass
        result = {"ok": False, "kind": "http_error", "error": f"HTTP {exc.code}: {detail}"}
    except Exception as exc:
        result = {"ok": False, "kind": getattr(exc, "kind", type(exc).__name__), "error": str(exc)[:500]}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


def resources():
    result = {"cpu_count": os.cpu_count()}
    try:
        result["load_average"] = list(os.getloadavg())
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.split(":", 1)[0] in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
                key, value = line.split(":", 1)
                result[key + "_kib"] = int(value.strip().split()[0])
    except (OSError, ValueError):
        pass
    return result


class Transport:
    """One subprocess per request provides a wall deadline, without retry."""
    def __init__(self, out, report, save):
        self.out, self.report, self.save = out, report, save
        self.deadline = time.monotonic() + TOTAL_SECONDS
        self.inference_calls = 0

    def request(self, route, payload=None, stage="metadata", timeout=REQUEST_SECONDS):
        self.report["current_stage"] = stage
        if route == "/api/chat":
            self.inference_calls += 1
            if self.inference_calls > 16:
                raise PilotStop("call_budget", "The 16-call inference limit was reached")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise PilotStop("total_deadline", "The 600-second total budget was reached")
        limit = min(float(timeout), REQUEST_SECONDS, remaining)
        self.report["last_transport"] = {"stage": stage, "route": route, "budget_seconds": round(limit, 3), "status": "running"}
        self.save()
        print("STAGE=" + stage, flush=True)
        command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "--http-worker"]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   cwd=str(self.out))
        started = time.monotonic()
        deadline = started + limit
        data = json.dumps({"route": route, "payload": payload, "timeout": limit}, ensure_ascii=False).encode()
        first = True
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(command, limit)
                try:
                    stdout, stderr = process.communicate(input=data if first else None, timeout=min(20, left))
                    break
                except subprocess.TimeoutExpired:
                    first = False
                    if time.monotonic() >= deadline:
                        raise
                    print(f"WAITING={stage}; seconds={int(time.monotonic() - started)}", flush=True)
        except BaseException as exc:
            process.kill()
            process.communicate()
            if isinstance(exc, subprocess.TimeoutExpired):
                self.report["last_transport"].update(status="client_deadline", seconds=round(time.monotonic() - started, 4))
                self.save()
                raise PilotStop("client_deadline", f"No complete response within {limit:.0f}s; server-side cause unknown",
                                round(time.monotonic() - started, 4)) from exc
            raise
        elapsed = round(time.monotonic() - started, 4)
        self.report["last_transport"].update(seconds=elapsed, status="worker_returned")
        self.save()
        if process.returncode or len(stdout) > MAX_BYTES + 10000:
            self.report["last_transport"]["status"] = "worker_failed"
            raise PilotStop("worker_failed", "Bounded local HTTP worker failed")
        result = strict_json(stdout)
        if not result.get("ok"):
            self.report["last_transport"].update(status="error", error_type=result.get("kind"), error=result.get("error"))
            self.save()
            raise PilotStop(str(result.get("kind", "transport_error")), str(result.get("error", "Unknown transport error")), elapsed)
        self.report["last_transport"]["status"] = "completed"
        self.save()
        return result["response"], elapsed


def load_verified_module(name, path):
    data = checked_file(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_HASHES[name + ".py"]:
        raise ValueError("Pinned module changed before import")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    module.__package__ = ""
    module.__spec__ = importlib.util.spec_from_file_location(name, path)
    sys.modules[name] = module
    exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def make_client(base_module, transport, report, save):
    class RecordingClient(base_module.OllamaClient):
        def __init__(self):
            super().__init__(model=MODEL, timeout=REQUEST_SECONDS)
            self.trial_id = "unset"
            self.expected = None
            self.answer_index = 0
            self.condition = "unset"

        def _json(self, route, payload=None, timeout=None):
            if route != "/api/chat" or not isinstance(payload, dict):
                raise ValueError("Live client accepts only the fixed chat path")
            payload.update(think=False, keep_alive="2m")
            self.current["request"] = copy.deepcopy(payload)
            save()
            response, elapsed = transport.request(route, payload, self.current["stage"])
            self.last_response = response
            self.current.update(response=copy.deepcopy(response), seconds=elapsed, transport_ok=True)
            save()
            return response, elapsed

        def generate(self, system, user, schema, seed):
            self.current = {"stage": self.trial_id + "/" + self.condition, "condition": self.condition,
                            "trial_id": self.trial_id, "started_at": now(), "status": "running"}
            report["calls"].append(self.current)
            save()
            try:
                receipt = super().generate(system, user, schema, seed)
                receipt.update({k: self.last_response.get(k) for k in (*TIMINGS, "thinking_characters")})
                self.current["receipt"] = receipt
                if receipt.get("returned_model") != MODEL:
                    raise PilotStop("returned_model_mismatch", "Response came from an unexpected model")
                if receipt.get("done") is not True or receipt.get("done_reason") == "length":
                    raise PilotStop("incomplete_response", "Model response was incomplete or token-limited")
                self.current["status"] = "completed"
                save()
                return receipt
            except Exception as exc:
                self.current.update(status="error", error=str(exc), error_type=getattr(exc, "kind", type(exc).__name__))
                if getattr(exc, "seconds", None) is not None:
                    self.current["seconds"] = exc.seconds
                save()
                raise

        def appraise(self, message, seed):
            self.condition = "persian_appraisal"
            receipt = super().appraise(message, seed)
            valid = base_module.valid_appraisal(receipt.get("parsed"), message)
            self.current["appraisal_valid"] = valid
            save()
            if not valid:
                raise PilotStop("invalid_appraisal", "Appraisal JSON or exact source quote failed validation")
            return receipt

        def answer(self, question, evidence, emotional_context, seed):
            if self.answer_index >= len(CONDITIONS):
                raise PilotStop("condition_budget", "Unexpected extra answer condition")
            self.condition = CONDITIONS[self.answer_index]
            target = self.expected if self.answer_index < 2 else None
            self.answer_index += 1
            receipt = super().answer(question, evidence, emotional_context, seed)
            grade = base_module.grade_answer(receipt, target, [x["evidence_id"] for x in evidence])
            self.current["grade"] = grade
            save()
            if not grade["pass"]:
                raise PilotStop("answer_validation_failed", grade["reason"])
            return receipt
    return RecordingClient()


def run(report_path, transport_factory=Transport):
    os.umask(0o077)
    source, prior, cases, source_hashes = validate_source(report_path)
    report_path = checked_file(report_path)
    name = "qwen-resume-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
    out = report_path.parent.parent / name
    out.mkdir(mode=0o700)
    destination = out / "report.json"
    report = {"schema": "nasuraya-qwen-resume/1", "started_at": now(), "source_report": str(report_path),
              "source_hashes": source_hashes, "synthetic_only": True, "production_state_modified": False,
              "cached_retrieval_replay": True, "new_memory_retrieval_executed": False,
              "core_status": "prior_pass_63_of_63", "core_rerun": False, "requested_model": MODEL,
              "request_seconds": REQUEST_SECONDS, "total_budget_seconds": TOTAL_SECONDS,
              "resources_before": resources(), "metadata": {}, "calls": [], "trials": [],
              "qwen_status": "running", "failed_stage": None}
    def save():
        temporary = out / "report.tmp"
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(temporary, destination)
    save()
    transport = transport_factory(out, report, save)
    print("RUN_DIR=" + str(out), flush=True)
    try:
        for key, route, payload in [("version", "/api/version", None), ("installed_model", "/api/tags", None),
                                    ("running_models", "/api/ps", None), ("model_info", "/api/show", {"model": MODEL})]:
            try:
                value, elapsed = transport.request(route, payload, "metadata/" + key, timeout=10)
                report["metadata"][key] = {"data": value, "seconds": elapsed}
            except Exception as exc:
                report["metadata"][key] = {"error": str(exc), "error_type": getattr(exc, "kind", type(exc).__name__)}
            save()
        report["current_stage"] = "metadata/model_verification"
        models = report["metadata"].get("installed_model", {}).get("data", {}).get("models", [])
        selected = next((m for m in models if MODEL in {m.get("name"), m.get("model")}), None)
        if not selected or not isinstance(selected.get("digest"), str):
            raise PilotStop("model_not_verified", "The exact installed model and digest were not found")
        report["model_digest"] = selected["digest"]
        prior_digest = prior.get("ollama_probe", {}).get("model_digest")
        report["same_digest_as_original_run"] = prior_digest == selected["digest"] if prior_digest else None
        if prior_digest and selected["digest"] != prior_digest:
            raise PilotStop("model_digest_changed", "Installed model changed since the original run; comparison stopped")
        request = {"model": MODEL, "stream": False, "think": False, "keep_alive": "2m",
                   "messages": [{"role": "user", "content": "Reply with exactly one word: READY"}],
                   "options": {"temperature": 0, "seed": 4700, "num_ctx": 1024, "num_predict": 32}}
        entry = {"stage": "preflight", "condition": "tiny_ready", "request": request, "status": "running"}
        report["calls"].append(entry)
        save()
        response, elapsed = transport.request("/api/chat", request, "preflight")
        entry.update(response=response, seconds=elapsed, transport_ok=True)
        entry["exact_ready"] = response.get("message", {}).get("content", "").strip() == "READY"
        entry["complete"] = response.get("done") is True and response.get("done_reason") != "length"
        entry["model_match"] = response.get("model") == MODEL
        entry["status"] = "completed"
        save()
        if not all(entry[k] for k in ("exact_ready", "complete", "model_match")):
            raise PilotStop("preflight_validation_failed", "Tiny request returned, but READY/model/completion validation failed")
        print("PREFLIGHT=PASS", flush=True)
        report["current_stage"] = "source_import"
        # The vendored helper uses a file loader internally; prevent stale cache
        # reads as well as writes without touching the old bundle's __pycache__.
        sys.pycache_prefix = str(out / "unused-bytecode-cache")
        client_module = load_verified_module("ollama_client", source / "ollama_client.py")
        load_verified_module("emotion_adapter", source / "emotion_adapter.py")
        pilot = load_verified_module("pilot", source / "pilot.py")
        client = make_client(client_module, transport, report, save)
        for n, case in enumerate(cases):
            tid = case["trial_id"]
            trial_root = out / tid
            trial_root.mkdir(mode=0o700)
            client.trial_id, client.expected, client.answer_index = tid, case["expected"]["a"], 0
            trial = {"trial_id": tid, "status": "running"}
            report["trials"].append(trial)
            save()
            result = pilot.live_phase(trial_root, case["spec"], case["recovery"], case["expected"], client, 4700 + n * 10)
            trial.update(status="completed", result=result)
            checks = result.get("checks", {})
            if len(checks) != 6 or not all(v is True for v in checks.values()):
                raise PilotStop("live_checks_failed", "Original six live checks did not all pass")
            save()
            print(f"TRIAL={n + 1}; LIVE_CHECKS=6/6", flush=True)
        report["qwen_status"] = "passed"
    except (Exception, KeyboardInterrupt) as exc:
        report["qwen_status"] = "failed_or_incomplete"
        report["failed_stage"] = report.get("current_stage", "validation")
        report["error_type"] = getattr(exc, "kind", type(exc).__name__)
        report["error"] = str(exc)[:700]
        if report["calls"] and report["calls"][-1].get("status") == "running":
            report["calls"][-1].update(status="error", error=report["error"], error_type=report["error_type"])
            if getattr(exc, "seconds", None) is not None:
                report["calls"][-1]["seconds"] = exc.seconds
        if report["trials"] and report["trials"][-1]["status"] == "running":
            report["trials"][-1].update(status="incomplete", failed_stage=report["failed_stage"])
    report["finished_at"] = now()
    report["resources_after"] = resources()
    report["source_inputs_unchanged"] = all(Path(p).is_file() and hashlib.sha256(Path(p).read_bytes()).hexdigest() == value
                                              for p, value in source_hashes.items())
    if not report["source_inputs_unchanged"]:
        report.update(qwen_status="failed_or_incomplete", failed_stage="source_integrity", error="Source inputs changed during replay")
    save()
    last_call = report["calls"][-1] if report["calls"] else {}
    last_response = last_call.get("response", {})
    metadata = report["metadata"]
    model_info = metadata.get("model_info", {}).get("data", {})
    loaded_models = metadata.get("running_models", {}).get("data", {}).get("models", [])
    loaded = next((m for m in loaded_models if MODEL in {m.get("name"), m.get("model")}), {})
    diagnostic = {"error_type": report.get("error_type"), "error": report.get("error", "")[:240],
                  "ollama_version": metadata.get("version", {}).get("data", {}).get("version"),
                  "quantization": model_info.get("details", {}).get("quantization_level"),
                  "capabilities": model_info.get("capabilities"),
                  "thinking_metadata": model_info.get("thinking"),
                  "loaded_before": {k: loaded.get(k) for k in ("size", "size_vram", "context_length")},
                  "inference_calls": len(report["calls"]), "completed_trials": sum(t["status"] == "completed" for t in report["trials"]),
                  "last_call_seconds": last_call.get("seconds"),
                  "last_transport": {k: report.get("last_transport", {}).get(k) for k in ("stage", "seconds", "budget_seconds", "status")},
                  "last_prompt_tokens": last_response.get("prompt_eval_count"), "last_output_tokens": last_response.get("eval_count"),
                  "last_durations_ms": {k: round(last_response[k] / 1e6, 2) for k in ("load_duration", "prompt_eval_duration", "eval_duration")
                                        if isinstance(last_response.get(k), (int, float))},
                  "cpu_count": report["resources_after"].get("cpu_count"),
                  "mem_available_kib": report["resources_after"].get("MemAvailable_kib")}
    print("CORE_STATUS=PRIOR_PASS_63_OF_63", flush=True)
    print("QWEN_STATUS=" + report["qwen_status"], flush=True)
    print("FAILED_STAGE=" + str(report["failed_stage"] or "none"), flush=True)
    print("MODEL_DIAGNOSTIC=" + json.dumps(diagnostic, ensure_ascii=False), flush=True)
    print("REPORT=" + str(destination), flush=True)
    return 0 if report["qwen_status"] == "passed" else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", help="Original synthetic pilot report.json")
    parser.add_argument("--http-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.http_worker:
        return http_worker()
    if not args.report:
        parser.error("--report is required")
    try:
        return run(args.report)
    except Exception as exc:
        print("CORE_STATUS=SOURCE_NOT_VERIFIED", flush=True)
        print("QWEN_STATUS=not_run", flush=True)
        print("FAILED_STAGE=source_validation", flush=True)
        print("MODEL_DIAGNOSTIC=" + json.dumps({"error_type": type(exc).__name__, "error": str(exc)[:700]}, ensure_ascii=False), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
