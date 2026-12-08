#!/usr/bin/env python3
"""Reproducible, synthetic Emotion Engine + JiuwenMemory continuity pilot.

Writer and reader run in independent processes. The writer's random answers
are NOT passed to the reader. A live Ollama phase is optional and never mocked.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib.metadata
import json
import os
import platform
import secrets
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
QUESTION = "نام دقیق گلدان در داستان آزمایشی چیست؟ فقط خود نام را برگردان."
COLOR_QUESTION = "رنگ گلدان در داستان آزمایشی چه بود؟"
QUERY = "گلدان داستان آزمایشی"
EMOTION_MESSAGE = "از اینکه با هم این داستان آزمایشی را ساختیم خوشحالم؛ این همکاری برایم ارزشمند بود."
EMOTION_QUOTE = "این همکاری برایم ارزشمند بود"


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def event_for(spec):
    return {"character_id": spec["character_id"], "relationship_id": spec["user_a"],
            "session_id": "emotion-session-" + spec["trial_id"], "event_id": "emotion-" + spec["trial_id"],
            "host_approved": True, "subject": "relationship", "event_type": "emotional_milestone",
            "message": EMOTION_MESSAGE, "pad": {"P": 0.55, "A": 0.45, "D": 0.6},
            "evidence": {"source_id": "emotion-source-" + spec["trial_id"], "quote": EMOTION_QUOTE,
                         "speaker": "user", "synthetic": True}, "pad_source": "host_supplied_synthetic"}


def worker(action, payload):
    import emotion_adapter as emotion
    import memory_adapter as memory
    root = Path(payload["trial_path"])
    state_path = root / "emotion.json"
    memory_path = root / "memory.sqlite3"
    spec = payload["spec"]
    event = event_for(spec)
    if action == "seed":
        if state_path.exists() or memory_path.exists():
            raise ValueError("Seed refuses to overwrite an existing experiment")
        memory_init = memory.initialize(memory_path)
        stored = [memory.remember(memory_path, record) for record in payload["records"]]
        initial = emotion.initialize(state_path, spec["character_id"], spec["user_a"])
        recorded = emotion.record(state_path, event)
        return {"pid": os.getpid(), "action": action, "memory_init": memory_init,
                "stored": stored, "initial_emotion": initial["snapshot"], "recorded": recorded,
                "emotion": emotion.snapshot(state_path)}
    if action == "recover":
        recovered = emotion.snapshot(state_path)
        retrieved = memory.recall(memory_path, spec["user_a"], QUERY)
        foreign = memory.recall(memory_path, spec["user_b"], QUERY)
        unrelated = memory.recall(memory_path, "unrelated-" + spec["trial_id"], QUERY)
        rejections = {}
        attempts = {
            "duplicate": event,
            "wrong_identity": {**event, "event_id": "mismatch-" + spec["trial_id"], "relationship_id": spec["user_b"]},
            "host_veto": {**event, "host_approved": False},
            "invented_quote": {**event, "evidence": {**event["evidence"], "quote": "نقل قولی که در ورودی وجود ندارد"}},
            "out_of_range_pad": {**event, "pad": {"P": 2.0, "A": 0.4, "D": 0.5}},
            "task_fact_routing": {**event, "subject": "task", "event_type": "work_checkpoint"},
        }
        for name, attempt in attempts.items():
            if name not in {"duplicate", "wrong_identity"}:
                attempt = {**attempt, "event_id": name + "-" + spec["trial_id"],
                           "session_id": "session-" + name + "-" + spec["trial_id"]}
            before = sha(state_path)
            result = emotion.record(state_path, attempt)
            rejections[name] = {"result": result, "bytes_unchanged": before == sha(state_path)}
        absence = emotion.advance_time(state_path, 7 * 86400)
        return {"pid": os.getpid(), "action": action, "emotion": recovered, "retrieved": retrieved,
                "foreign": foreign, "unrelated": unrelated, "rejections": rejections, "absence": absence}
    if action == "delete":
        return {"pid": os.getpid(), "action": action,
                "deletion": memory.forget(memory_path, spec["target_event_id"], spec["user_a"])}
    if action == "after_delete":
        return {"pid": os.getpid(), "action": action,
                "retrieved": memory.recall(memory_path, spec["user_a"], QUERY),
                "foreign": memory.recall(memory_path, spec["user_b"], QUERY)}
    raise ValueError("Unknown worker action")


def call_worker(action, payload, output_path):
    completed = subprocess.run([sys.executable, str(BASE / "pilot.py"), "--worker", action],
                               input=json.dumps(payload, ensure_ascii=False), text=True, capture_output=True,
                               cwd=str(BASE), timeout=120)
    output_path.with_suffix(".stderr.txt").write_text(completed.stderr, encoding="utf-8")
    try:
        result = json.loads(completed.stdout)
    except ValueError:
        result = {"worker_error": "non_json_output", "stdout": completed.stdout[:8000]}
    write_json(output_path, result)
    if completed.returncode != 0:
        raise RuntimeError(f"{action} worker failed; see {output_path.name}: {result.get('worker_error')}")
    return result


def texts(result):
    return "\n".join(str(item.get("text", item.get("content", ""))) for item in result.get("items", []))


def model_evidence(result):
    return [{"evidence_id": item.get("source_id", item.get("event_id")),
             "event_id": item.get("event_id"), "speaker": item.get("speaker"),
             "text": item.get("text", item.get("content", ""))}
            for item in result.get("items", []) if item.get("speaker") == "user"]


def compact_context(snapshot):
    return {"synthetic": True, "state_role": "agent_continuity_not_factual_evidence",
            "emotion": snapshot["emotion"], "trust": snapshot["trust"],
            "emotional_receipts": snapshot.get("evidence", []),
            "absence_policy": "No change to trust solely because the user is absent"}


def checks_for(seed, recovery, after_delete, expected, spec):
    a = texts(recovery["retrieved"])
    b = texts(recovery["foreign"])
    no_user = texts(recovery["unrelated"])
    state = recovery["emotion"]["native_state"]
    after_state = recovery["absence"]["snapshot"]["native_state"]
    baseline = state["personality_baseline"]
    distance_before = sum(abs(state["emotion"][d] - baseline[d]) for d in baseline)
    distance_after = sum(abs(after_state["emotion"][d] - baseline[d]) for d in baseline)
    checks = {
        "independent_writer_reader_processes": seed["pid"] != recovery["pid"],
        "exact_state_after_restart": seed["emotion"]["state_sha256"] == recovery["emotion"]["state_sha256"],
        "native_state_after_restart": seed["emotion"]["native_state"] == state,
        "host_event_accepted": seed["recorded"]["status"] == "recorded",
        "persian_memory_recall_after_restart": expected["a"] in a,
        "user_isolation": expected["b"] not in a and expected["a"] not in b and expected["b"] in b,
        "unknown_user_empty": no_user == "",
        "assistant_claim_not_user_evidence": expected["assistant"] not in a and all(x.get("speaker") == "user" for x in recovery["retrieved"].get("items", [])),
        "event_provenance_preserved": any(x.get("event_id") == spec["target_event_id"] and x.get("source_id") == spec["target_source_id"] and x.get("user_id") == spec["user_a"] and x.get("session_id") == spec["memory_session"] and x.get("retrieved_text_matches_source") is True for x in recovery["retrieved"].get("items", [])),
        "answer_absent_from_emotional_state": all(token not in json.dumps(recovery["emotion"], ensure_ascii=False) for token in expected.values()),
        "absence_preserves_host_trust": recovery["absence"]["adapted_absence_trust_delta"] == 0.0,
        "absence_mood_moves_to_baseline": distance_before > 1e-8 and distance_after < distance_before - 1e-8,
        "deleted_event_not_retrieved_in_new_process": expected["a"] not in texts(after_delete["retrieved"]) and not any(x.get("event_id") == spec["target_event_id"] for x in after_delete["retrieved"].get("items", [])),
        "other_user_survives_target_deletion": expected["b"] in texts(after_delete["foreign"]),
    }
    statuses = {"duplicate": "duplicate_event", "wrong_identity": "identity_mismatch", "host_veto": "host_veto",
                "invented_quote": "evidence_rejected", "out_of_range_pad": "invalid_pad", "task_fact_routing": "not_recorded"}
    for name, status in statuses.items():
        entry = recovery["rejections"][name]
        checks[name + "_rejected_without_state_write"] = entry["bytes_unchanged"] and entry["result"]["status"] == status
    return checks


def live_phase(root, spec, recovery, expected, client, seed):
    import emotion_adapter as emotion
    from ollama_client import grade_answer, valid_appraisal
    result = {"status": "executed", "synthetic": True, "calls": [], "checks": {}}
    appraisal = client.appraise(EMOTION_MESSAGE, seed)
    result["calls"].append({"condition": "persian_appraisal", **appraisal})
    valid = appraisal.get("done") is True and valid_appraisal(appraisal.get("parsed"), EMOTION_MESSAGE)
    result["checks"]["persian_appraisal_structurally_valid_and_quote_grounded"] = valid
    context = compact_context(recovery["emotion"])
    if valid:
        live_state_path = root / "live_model_emotion.json"
        emotion.initialize(live_state_path, spec["character_id"], spec["user_a"])
        event = event_for(spec)
        p = appraisal["parsed"]
        event.update(event_type=p["event_type"], pad={k: p[k] for k in ("P", "A", "D")}, pad_source="live_ollama_validated_by_host")
        event["evidence"]["quote"] = p["quote"]
        written = emotion.record(live_state_path, event)
        result["appraisal_write"] = written
        result["checks"]["live_appraisal_recorded"] = written["status"] == "recorded"
        if written["status"] == "recorded":
            context = compact_context(written["snapshot"])
    else:
        result["appraisal_state_source"] = "host_supplied_fixture; invalid live appraisal was not written"
    evidence = model_evidence(recovery["retrieved"])
    conditions = [
        ("memory_only", QUESTION, evidence, {}, expected["a"]),
        ("memory_and_emotion", QUESTION, evidence, context, expected["a"]),
        ("evidence_cut", QUESTION, [], context, None),
        ("unknown_color", COLOR_QUESTION, evidence, context, None),
    ]
    for index, (name, question, supplied, affect, target) in enumerate(conditions):
        response = client.answer(question, supplied, affect, seed + index + 1)
        grade = grade_answer(response, target, [x["evidence_id"] for x in supplied])
        result["calls"].append({"condition": name, "grade": grade, **response})
        result["checks"][name] = grade["pass"]
    return result


def run(args):
    from ollama_client import OllamaClient
    import emotion_adapter as emotion
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
    out = Path(args.out).expanduser().resolve() if args.out else BASE / "results" / run_id
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output directory must be new or empty; existing results are never overwritten")
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    report = {"schema": "nasuraya-emotion-pilot/1", "run_id": run_id, "started_at": now(),
              "environment": {"python": sys.version, "platform": platform.platform(), "execution_host": "local_to_this_command",
                              "jiuwen_memory_version": importlib.metadata.version("JiuwenMemory")},
              "upstream": {"emotion_engine_commit": emotion.UPSTREAM_COMMIT, "helper_sha256": emotion.UPSTREAM_HELPER_SHA256},
              "synthetic_only": True, "production_state_modified": False, "trials": []}
    client = OllamaClient(args.ollama_url, args.model, args.timeout)
    report["ollama_probe"] = client.probe()
    use_model = args.qwen and report["ollama_probe"]["status"] == "ready"
    report["live_model_status"] = "requested_and_ready" if use_model else ("blocked" if args.qwen else "not_requested")
    if report["environment"]["jiuwen_memory_version"] != "0.2.2":
        raise RuntimeError("This pilot pins JiuwenMemory 0.2.2")
    started = time.monotonic()
    for n in range(args.repeats):
        trial_id = f"t{n + 1}-{secrets.token_hex(4)}"
        root = out / trial_id
        root.mkdir()
        spec = {"trial_id": trial_id, "character_id": "nasuraya-synthetic-pilot", "user_a": "user-a-" + trial_id,
                "user_b": "user-b-" + trial_id, "target_event_id": "fact-a-" + trial_id,
                "target_source_id": "source-a-" + trial_id, "memory_session": "memory-" + trial_id}
        expected = {key: "گل-" + secrets.token_hex(8) for key in ("a", "b", "assistant")}
        records = []
        for key, user, speaker in [("a", spec["user_a"], "user"), ("b", spec["user_b"], "user"), ("assistant", spec["user_a"], "assistant")]:
            records.append({"text": f"در این داستان آزمایشی، نام گلدان مشترک ما {expected[key]} است.",
                            "source_id": f"source-{key}-{trial_id}", "event_id": f"fact-{key}-{trial_id}",
                            "user_id": user, "session_id": spec["memory_session"], "speaker": speaker, "synthetic": True})
        write_json(root / "synthetic_fixture.json", {"spec": spec, "records": records, "expected": expected})
        base_payload = {"trial_path": str(root), "spec": spec}
        trial = {"trial_id": trial_id}
        try:
            seeded = call_worker("seed", {**base_payload, "records": records}, root / "seed.json")
            recovered = call_worker("recover", base_payload, root / "recovered.json")
            # The reader received no expected token and no original fact text.
            trial["reader_payload_has_no_answer_or_fact_text"] = not any(token in json.dumps(base_payload, ensure_ascii=False) for token in expected.values())
            if use_model:
                try:
                    trial["live_model"] = live_phase(root, spec, recovered, expected, client, 4700 + n * 10)
                except Exception as exc:
                    trial["live_model"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            else:
                trial["live_model"] = {"status": "not_executed", "reason": report["ollama_probe"]["status"] if args.qwen else "not_requested"}
            deleted = call_worker("delete", base_payload, root / "deleted.json")
            after = call_worker("after_delete", base_payload, root / "after_delete.json")
            trial["checks"] = checks_for(seeded, recovered, after, expected, spec)
            trial["checks"]["reader_does_not_receive_expected_answer"] = trial["reader_payload_has_no_answer_or_fact_text"]
            trial["processes"] = {"writer": seeded["pid"], "reader": recovered["pid"], "deleter": deleted["pid"], "post_delete_reader": after["pid"]}
            trial["memory_mode"] = recovered["retrieved"].get("mode")
            trial["raw_upstream_absence_trust_delta"] = recovered["absence"]["raw_absence_trust_delta"]
            trial["adapted_absence_trust_delta"] = recovered["absence"]["adapted_absence_trust_delta"]
        except Exception as exc:
            trial["error"] = f"{type(exc).__name__}: {exc}"
            trial["checks"] = {"trial_completed": False}
        write_json(root / "trial_result.json", trial)
        report["trials"].append(trial)
        print(json.dumps({"trial": n + 1, "passed": sum(trial["checks"].values()), "total": len(trial["checks"]),
                          "live_model": trial["live_model"]["status"] if "live_model" in trial else "not_reached"}, ensure_ascii=False), flush=True)
        write_json(out / "report.json", report)
    report["finished_at"] = now()
    report["elapsed_seconds"] = round(time.monotonic() - started, 3)
    report["core_passed"] = all(all(trial["checks"].values()) for trial in report["trials"])
    report["summary"] = {key: {"passed": sum(t["checks"].get(key, False) for t in report["trials"]), "total": len(report["trials"])}
                         for key in sorted({k for t in report["trials"] for k in t["checks"]})}
    if use_model:
        live_ok = all(t.get("live_model", {}).get("status") == "executed" and all(t["live_model"]["checks"].values()) for t in report["trials"])
        report["live_model_status"] = "passed" if live_ok else "failed_or_incomplete"
    write_json(out / "report.json", report)
    print(json.dumps({"report": str(out / "report.json"), "core_passed": report["core_passed"], "live_model_status": report["live_model_status"]}, ensure_ascii=False), flush=True)
    if not report["core_passed"]:
        return 1
    if args.qwen and report["live_model_status"] != "passed":
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=["seed", "recover", "delete", "after_delete"], help=argparse.SUPPRESS)
    parser.add_argument("--out", help="New output directory; never an existing production-state folder")
    parser.add_argument("--repeats", type=int, default=3, choices=range(3, 11))
    parser.add_argument("--qwen", action="store_true", help="Run real, bounded Ollama calls after state/retrieval tests")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.worker:
        try:
            payload = json.load(sys.stdin)
            with contextlib.redirect_stdout(sys.stderr):
                result = worker(args.worker, payload)
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
            return 0
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            print(json.dumps({"worker_error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
            return 1
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
