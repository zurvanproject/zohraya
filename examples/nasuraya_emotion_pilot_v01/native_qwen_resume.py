#!/usr/bin/env python3
"""Replay the verified synthetic pilot through the existing native Qwen service.

This is a distinct llama.cpp backend result. Ollama is not retested, and matching
model aliases do not establish matching weights across serving backends.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import types

sys.dont_write_bytecode = True
HELPER_SHA = "c4d304f2750e25fd9a394ed6bc8819a7efb4d7563709e893f9bd38c6d7d39efe"
DEFAULT_REPORT = "/root/nasuraya-experiments/emotion-pilot-20261208T192639Z-f1d0bd41/results/20261208T192648Z-280468/report.json"
CONDITIONS = ("memory_only", "memory_and_emotion", "evidence_cut", "unknown_color")
INFO_KEYS = ("unit", "pid", "start_ticks", "base_url", "model_file_basename", "alias", "auth_configured", "context_option")


def load_sibling(name, filename, expected=None):
    path = Path(__file__).absolute().parent / filename
    if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file() or path.stat().st_size > 200000:
        raise ValueError("Sibling source unavailable")
    data = path.read_bytes()
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Pinned validation helper checksum mismatch")
    module = types.ModuleType(name)
    module.__file__, module.__package__ = str(path), ""
    sys.modules[name] = module
    exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def error_kind(exc):
    value = getattr(exc, "kind", type(exc).__name__)
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", value) else "operation_failed"


def request_body(model, messages, seed, schema=None, max_tokens=256):
    body = {"model": model, "messages": messages, "stream": False, "temperature": 0,
            "seed": seed, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none"}
    if schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "nasuraya_synthetic_pilot", "strict": True, "schema": schema}}
    return body


def native_call(transport, payload, stage, report, save, helper, parse_json=True):
    entry = {"stage": stage, "started_at": helper.now(), "status": "running", "request": copy.deepcopy(payload)}
    report["calls"].append(entry)
    report["current_stage"] = stage
    save()
    try:
        response, elapsed = transport.request("/v1/chat/completions", payload, stage=stage, timeout=120)
        entry.update(response=copy.deepcopy(response), seconds=elapsed, transport_ok=True)
        save()
        if response.get("model") != payload["model"]:
            raise helper.PilotStop("returned_model_mismatch", "Unexpected runtime model alias")
        choices = response.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or choices[0].get("index") != 0:
            raise helper.PilotStop("invalid_choices", "Expected one indexed native completion")
        choice = choices[0]
        if choice.get("tool_calls_present") is True or choice.get("message", {}).get("tool_calls"):
            raise helper.PilotStop("unexpected_tool_call", "This pilot accepts text answers only")
        content = choice.get("message", {}).get("content")
        if not isinstance(content, str):
            raise helper.PilotStop("invalid_content", "Expected a text completion")
        usage = response.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}
        receipt = {"native_backend": "native_llama_cpp", "requested_model": payload["model"],
                   "returned_model": response["model"], "seconds": elapsed, "raw_content": content,
                   "done": choice.get("finish_reason") == "stop", "done_reason": choice.get("finish_reason"),
                   "native_finish_reason": choice.get("finish_reason"), "native_usage": copy.deepcopy(usage),
                   "prompt_eval_count": usage.get("prompt_tokens"), "eval_count": usage.get("completion_tokens"),
                   "reasoning_characters": response.get("reasoning_characters"), "request": copy.deepcopy(payload)}
        entry["receipt"] = receipt
        if parse_json:
            try:
                receipt["parsed"] = helper.strict_json(content)
            except (TypeError, ValueError):
                receipt["parse_error"] = "invalid_or_nonunique_json"
        if receipt["done"] is not True:
            raise helper.PilotStop("incomplete_response", "Native completion did not finish normally")
        entry["status"] = "completed"
        save()
        return receipt
    except Exception as exc:
        entry.update(status="error", error_type=error_kind(exc))
        if type(getattr(exc, "http_status", None)) is int and 100 <= exc.http_status <= 599:
            entry["http_status"] = exc.http_status
        if isinstance(getattr(exc, "seconds", None), (int, float)):
            entry["seconds"] = exc.seconds
        save()
        raise


def make_client(base_module, transport, report, save, helper, model):
    class NativeClient(base_module.OllamaClient):
        def __init__(self):
            # Only original prompt construction is inherited. No Ollama client,
            # URL, probe, digest, or Ollama transport is used for this backend.
            self.model, self.trial_id, self.expected, self.answer_index = model, "unset", None, 0
            self.condition = "unset"

        def generate(self, system, user, schema, seed):
            payload = request_body(self.model, [{"role": "system", "content": system}, {"role": "user", "content": user}], seed, schema)
            return native_call(transport, payload, self.trial_id + "/" + self.condition, report, save, helper)

        def appraise(self, message, seed):
            self.condition = "persian_appraisal"
            receipt = super().appraise(message, seed)
            valid = base_module.valid_appraisal(receipt.get("parsed"), message)
            report["calls"][-1]["appraisal_valid"] = valid
            save()
            if not valid:
                report["calls"][-1]["status"] = "rejected"
                raise helper.PilotStop("invalid_appraisal", "Appraisal structure or source quote failed validation")
            return receipt

        def answer(self, question, evidence, emotional_context, seed):
            if self.answer_index >= len(CONDITIONS):
                raise helper.PilotStop("condition_budget", "Unexpected extra answer")
            self.condition = CONDITIONS[self.answer_index]
            target = self.expected if self.answer_index < 2 else None
            self.answer_index += 1
            receipt = super().answer(question, evidence, emotional_context, seed)
            grade = base_module.grade_answer(receipt, target, [x["evidence_id"] for x in evidence])
            report["calls"][-1]["grade"] = grade
            save()
            if not grade["pass"]:
                report["calls"][-1]["status"] = "rejected"
                raise helper.PilotStop("answer_validation_failed", "Answer or evidence identifier mismatch")
            return receipt
    return NativeClient()


def run(report_path, service=None, helper=None, discover_only=False):
    helper = helper or load_sibling("nasu_pinned_qwen_resume", "qwen_resume.py", HELPER_SHA)
    service = service or load_sibling("nasu_native_qwen_service", "native_qwen_service.py")
    source, prior, cases, hashes = helper.validate_source(report_path)
    report_path = helper.checked_file(report_path)
    os.umask(0o077)
    out = report_path.parent.parent / ("native-qwen-" + helper.now().replace(":", "").replace("+", "_") + "-" + secrets.token_hex(4))
    out.mkdir(mode=0o700)
    destination = out / "report.json"
    report = {"schema": "nasuraya-native-qwen-resume/1", "backend": "native_llama_cpp", "started_at": helper.now(),
              "source_report": str(report_path), "source_hashes": hashes, "synthetic_only": True,
              "production_state_modified": False, "production_services_modified": False,
              "core_status": "prior_pass_63_of_63", "core_rerun": False, "cached_retrieval_replay": True,
              "new_memory_retrieval_executed": False, "original_weights_match": None, "ollama_retested": False,
              "model_identity_basis": "service ownership and runtime alias; cross-backend weights not established",
              "runtime_per_slot_context_limit": None, "context_window_match": None,
              "request_seconds": 120, "total_budget_seconds": 600, "calls": [], "trials": [], "metadata": {},
              "qwen_status": "running", "current_stage": "service_discovery", "failed_stage": None}
    def save():
        temp = out / "report.tmp"
        temp.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(temp, destination)
    save()
    print("RUN_DIR=" + str(out), flush=True)
    try:
        info, private_config = service.discover()
        report["service"] = {key: info.get(key) for key in INFO_KEYS if key in info}
        print("SERVICE=" + json.dumps(report["service"], ensure_ascii=False), flush=True)
        save()
        transport = service.Transport(out, report, save, private_config)
        for route, key in [("/health", "health"), ("/v1/models", "models")]:
            report["current_stage"] = "metadata/" + key
            response, elapsed = transport.request(route, stage=report["current_stage"], timeout=5)
            report["metadata"][key] = {"data": response, "seconds": elapsed}
            save()
        report["current_stage"] = "runtime_model_verification"
        if report["metadata"]["health"]["data"].get("status") != "ok":
            raise helper.PilotStop("service_not_ready", "Native service did not report readiness")
        models = report["metadata"]["models"]["data"].get("data")
        if not isinstance(models, list) or len(models) != 1 or not isinstance(models[0].get("id"), str) or not 1 <= len(models[0]["id"]) <= 512:
            raise helper.PilotStop("runtime_model_ambiguous", "One runtime model alias is required")
        model = models[0]["id"]
        if not any("qwen" in str(value).lower() for value in (model, info.get("model_file_basename", ""))):
            raise helper.PilotStop("qwen_name_not_verified", "Runtime alias and file basename do not identify Qwen")
        report["requested_model"] = model
        report["configured_alias_matches_runtime"] = info.get("alias") == model if info.get("alias") else None
        save()
        if discover_only:
            report["qwen_status"] = "not_run_discovery_only"
        else:
            preflight = request_body(model, [{"role": "user", "content": "Reply with exactly one word: READY"}], 4700, max_tokens=32)
            receipt = native_call(transport, preflight, "preflight", report, save, helper, parse_json=False)
            ready = receipt["raw_content"].strip() == "READY"
            report["calls"][-1]["exact_ready"] = ready
            save()
            if not ready:
                raise helper.PilotStop("preflight_validation_failed", "Tiny native completion did not return READY")
            print("PREFLIGHT=PASS", flush=True)
            report["current_stage"] = "source_import"
            sys.pycache_prefix = str(out / "unused-bytecode-cache")
            original_client = helper.load_verified_module("ollama_client", source / "ollama_client.py")
            helper.load_verified_module("emotion_adapter", source / "emotion_adapter.py")
            pilot = helper.load_verified_module("pilot", source / "pilot.py")
            client = make_client(original_client, transport, report, save, helper, model)
            for n, case in enumerate(cases):
                tid = case["trial_id"]; trial_root = out / tid; trial_root.mkdir(mode=0o700)
                client.trial_id, client.expected, client.answer_index = tid, case["expected"]["a"], 0
                trial = {"trial_id": tid, "status": "running"}; report["trials"].append(trial); save()
                result = pilot.live_phase(trial_root, case["spec"], case["recovery"], case["expected"], client, 4700 + n * 10)
                trial.update(status="completed", result=result)
                checks = result.get("checks", {})
                if len(checks) != 6 or not all(v is True for v in checks.values()):
                    raise helper.PilotStop("live_checks_failed", "Original six live checks did not all pass")
                save(); print(f"TRIAL={n + 1}; LIVE_CHECKS=6/6", flush=True)
            report["qwen_status"] = "passed"
    except (Exception, KeyboardInterrupt) as exc:
        report.update(qwen_status="failed_or_incomplete", failed_stage=report["current_stage"], error_type=error_kind(exc))
        if type(getattr(exc, "http_status", None)) is int and 100 <= exc.http_status <= 599:
            report["http_status"] = exc.http_status
        if report["trials"] and report["trials"][-1]["status"] == "running":
            report["trials"][-1].update(status="incomplete", failed_stage=report["failed_stage"])
    report["finished_at"] = helper.now()
    try:
        report["source_inputs_unchanged"] = all(helper.checked_file(p).is_file() and hashlib.sha256(Path(p).read_bytes()).hexdigest() == value for p, value in hashes.items())
    except Exception:
        report["source_inputs_unchanged"] = False
    if not report["source_inputs_unchanged"]:
        report.update(qwen_status="failed_or_incomplete", failed_stage="source_integrity", error_type="source_inputs_changed")
    save()
    last = report["calls"][-1] if report["calls"] else {}
    usage = last.get("receipt", {}).get("native_usage", {})
    diagnostic = {"backend": "native_llama_cpp", "unit": report.get("service", {}).get("unit"),
                  "base_url": report.get("service", {}).get("base_url"),
                  "model_file_basename": report.get("service", {}).get("model_file_basename"),
                  "auth_configured": report.get("service", {}).get("auth_configured"),
                  "model": report.get("requested_model"), "error_type": report.get("error_type"),
                  "http_status": report.get("http_status"),
                  "calls": len(report["calls"]), "last_seconds": last.get("seconds"),
                  "completed_trials": sum(t["status"] == "completed" for t in report["trials"]),
                  "prompt_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                  "source_unchanged": report["source_inputs_unchanged"], "original_weights_match": None, "ollama_retested": False}
    print("CORE_STATUS=PRIOR_PASS_63_OF_63", flush=True)
    print("BACKEND=native_llama_cpp", flush=True)
    print("QWEN_STATUS=" + report["qwen_status"], flush=True)
    print("FAILED_STAGE=" + str(report["failed_stage"] or "none"), flush=True)
    print("MODEL_DIAGNOSTIC=" + json.dumps(diagnostic, ensure_ascii=False), flush=True)
    print("REPORT=" + str(destination), flush=True)
    return 0 if report["qwen_status"] in {"passed", "not_run_discovery_only"} else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", default=DEFAULT_REPORT)
    parser.add_argument("--discover-only", action="store_true", help="Validate and inspect the existing service without inference")
    parser.add_argument("--http-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.http_worker:
            return load_sibling("nasu_native_qwen_service", "native_qwen_service.py").http_worker()
        return run(args.report, discover_only=args.discover_only)
    except Exception as exc:
        print("QWEN_STATUS=not_run", flush=True)
        print("FAILED_STAGE=source_or_bootstrap_validation", flush=True)
        print("MODEL_DIAGNOSTIC=" + json.dumps({"error_type": error_kind(exc)}), flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
