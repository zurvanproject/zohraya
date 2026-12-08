"""Unit tests with SYNTHETIC FAKE TRANSPORT: not evidence of live Qwen inference.

The original pinned Emotion Engine adapter is used for replay state writes.
Fixtures represent cached retrieval receipts; no Jiuwen or network is invoked.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import re
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE / "payload" if (HERE / "payload" / "pilot.py").is_file() else HERE
MODEL = "qwen3:4b-instruct"
DIGEST = "a" * 64


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def make_prior_fixture(parent):
    """Build clearly synthetic unit fixtures, never a claimed server report."""
    bundle = parent / "fixture_bundle"
    verified_paths = (
        "pilot.py", "ollama_client.py", "emotion_adapter.py",
        "vendor/emotion-engine/scripts/emotion_engine_utils.py",
        "vendor/emotion-engine/emotion-state-template.json",
        "vendor/emotion-engine/spec/emotion-state.schema.json",
    )
    for relative in verified_paths:
        destination = bundle / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PAYLOAD / relative, destination)
    run_root = bundle / "results" / "unit_prior"
    run_root.mkdir(parents=True)
    trials = []
    for n in range(1, 4):
        tid = f"t{n}-{str(n) * 8}"
        case_root = run_root / tid
        case_root.mkdir()
        spec = {
            "trial_id": tid, "character_id": "nasuraya-synthetic-pilot",
            "user_a": "user-a-" + tid, "user_b": "user-b-" + tid,
            "target_event_id": "fact-a-" + tid,
            "target_source_id": "source-a-" + tid,
            "memory_session": "memory-" + tid,
        }
        expected = {key: "گل-" + f"{n}{i}" * 8 for i, key in enumerate(("a", "b", "assistant"), 1)}
        records = []
        for key, user, speaker in (("a", spec["user_a"], "user"), ("b", spec["user_b"], "user"), ("assistant", spec["user_a"], "assistant")):
            records.append({
                "text": f"در این داستان آزمایشی، نام گلدان مشترک ما {expected[key]} است.",
                "source_id": f"source-{key}-{tid}", "event_id": f"fact-{key}-{tid}",
                "user_id": user, "session_id": spec["memory_session"],
                "speaker": speaker, "synthetic": True,
            })
        native = json.loads((PAYLOAD / "vendor/emotion-engine/emotion-state-template.json").read_text())
        native["identity"].update(character_id=spec["character_id"], relationship_id=spec["user_a"], status="bound")
        snapshot = {
            "synthetic": True, "identity": native["identity"],
            "emotion": native["emotion"], "trust": native["trust"], "evidence": [],
            "native_state": native, "state_sha256": "0" * 64,
        }
        recalled = dict(records[0], retrieved_text_matches_source=True, score=1.0, unit_id="synthetic-unit-" + tid)
        recovered = {
            "action": "recover", "pid": 101 + n, "emotion": snapshot,
            "retrieved": {"items": [recalled], "mode": "host_sqlite_source_plus_jiuwen_rehydration"},
        }
        write_json(case_root / "synthetic_fixture.json", {"spec": spec, "records": records, "expected": expected})
        write_json(case_root / "recovered.json", recovered)
        (case_root / "memory.sqlite3").write_bytes(b"UNIT_FIXTURE_NOT_A_LIVE_DATABASE")
        trials.append({"trial_id": tid, "checks": {f"unit_check_{i}": True for i in range(21)}})
    report = {
        "schema": "nasuraya-emotion-pilot/1", "synthetic_only": True,
        "production_state_modified": False, "core_passed": True,
        "live_model_status": "failed_or_incomplete", "trials": trials,
        "run_id": "unit_prior", "unit_test_fixture": True,
        "ollama_probe": {"status": "ready", "requested_model": MODEL, "model_digest": DIGEST},
        "upstream": {"emotion_engine_commit": "e7fab5c3984a4885ac74c972d573b05b45a8c496"},
    }
    path = run_root / "report.json"
    write_json(path, report)
    return bundle, path


def hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def fake_transport_factory(mode="success"):
    """Synthetic deterministic responses; this never contacts Ollama."""
    class FakeTransport:
        instances = []

        def __init__(self, out, report, save):
            self.out, self.report, self.save = out, report, save
            self.requests = []
            self.inferences = []
            self.__class__.instances.append(self)

        def request(self, route, payload=None, stage="test", timeout=180):
            self.report["current_stage"] = stage
            self.requests.append((route, payload, stage))
            if route == "/api/version":
                return {"version": "unit-test-only"}, 0.001
            if route == "/api/tags":
                return {"models": [{"name": MODEL, "model": MODEL, "digest": DIGEST}]}, 0.001
            if route == "/api/ps":
                return {"models": [{"name": MODEL, "model": MODEL, "digest": DIGEST, "size": 1, "size_vram": 0, "context_length": 4096}]}, 0.001
            if route == "/api/show":
                return {"details": {"family": "qwen3"}, "capabilities": ["completion"], "thinking": {"values": [False], "default": False}}, 0.001
            if route != "/api/chat":
                raise AssertionError("Unexpected route " + route)
            self.inferences.append((payload, stage))
            if mode == "late_timeout" and len(self.inferences) == 4:
                raise TimeoutError("unit simulated late timeout")
            if mode == "first_timeout" and len(self.inferences) == 1:
                raise TimeoutError("unit simulated first timeout")
            text = payload["messages"][-1]["content"]
            if "READY" in text and not text.startswith("{"):
                content = "READY"
            else:
                user = json.loads(text)
                if "message" in user:
                    quote = "نقل ساختگیِ آزمون" if mode == "invalid_appraisal" else user["message"]
                    content = json.dumps({"event_type": "emotional_milestone", "quote": quote, "P": 0.5, "A": 0.4, "D": 0.6}, ensure_ascii=False)
                else:
                    evidence = user["user_evidence"]
                    known = bool(evidence) and "رنگ" not in user["question"]
                    answer = re.search(r"گل-[0-9a-f]+", evidence[0]["text"]).group(0) if known else None
                    content = json.dumps({"answer": answer, "unknown": not known, "evidence_ids": [evidence[0]["evidence_id"]] if known else []}, ensure_ascii=False)
            response = {
                "model": MODEL, "message": {"content": content}, "done": True,
                "done_reason": "stop", "total_duration": 1000000, "load_duration": 100,
                "prompt_eval_duration": 100, "prompt_eval_count": 20,
                "eval_duration": 100, "eval_count": 10,
            }
            if mode == "incomplete_appraisal" and len(self.inferences) == 2:
                response["done"] = False
            if mode == "wrong_model" and len(self.inferences) == 2:
                response["model"] = "unexpected-model"
            return response, 0.001
    return FakeTransport


class ResumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("resume_under_test", HERE / "qwen_resume.py")
        cls.runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.runner)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="qwen-resume-unit-")
        self.addCleanup(self.tmp.cleanup)
        self.bundle, self.prior = make_prior_fixture(Path(self.tmp.name))

    def execute(self, mode):
        prior_hashes = hashes(self.bundle)
        transport = fake_transport_factory(mode)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = self.runner.run(self.prior, transport_factory=transport)
        generated = list((self.bundle / "results").glob("qwen-resume-*/report.json"))
        self.assertEqual(len(generated), 1)
        value = json.loads(generated[0].read_text())
        for relative, digest in prior_hashes.items():
            self.assertEqual(hashlib.sha256((self.bundle / relative).read_bytes()).hexdigest(), digest, relative)
        self.assertTrue(value["source_inputs_unchanged"])
        return code, value, transport.instances[0], generated[0].parent, output.getvalue()

    def test_synthetic_transport_success_replays_three_trials(self):
        code, result, transport, out, printed = self.execute("success")
        self.assertEqual(code, 0)
        self.assertEqual(result["qwen_status"], "passed")
        self.assertTrue(result["cached_retrieval_replay"])
        self.assertFalse(result["new_memory_retrieval_executed"])
        self.assertEqual(len(transport.inferences), 16)
        self.assertEqual(len(result["trials"]), 3)
        self.assertEqual(len(list(out.glob("t*/live_model_emotion.json"))), 3)
        for trial in result["trials"]:
            self.assertEqual(len(trial["result"]["checks"]), 6)
            self.assertTrue(all(trial["result"]["checks"].values()))
        for request, _ in transport.inferences:
            self.assertIs(request["think"], False)
            self.assertIs(request["stream"], False)
            self.assertEqual(request["model"], MODEL)
        self.assertIn("QWEN_STATUS=passed", printed)

    def test_late_timeout_keeps_completed_receipts_and_stops(self):
        code, result, transport, out, _ = self.execute("late_timeout")
        self.assertEqual(code, 2)
        self.assertEqual(result["qwen_status"], "failed_or_incomplete")
        self.assertEqual(len(transport.inferences), 4)
        self.assertEqual(len(result["calls"]), 4)
        self.assertEqual([x["status"] for x in result["calls"]], ["completed", "completed", "completed", "error"])
        self.assertEqual(result["calls"][2]["condition"], "memory_only")
        self.assertTrue(result["calls"][2]["grade"]["pass"])
        self.assertTrue(result["failed_stage"].endswith("/memory_and_emotion"))
        self.assertEqual(len(result["trials"]), 1)

    def test_first_timeout_does_not_attempt_appraisal(self):
        code, result, transport, out, _ = self.execute("first_timeout")
        self.assertEqual(code, 2)
        self.assertEqual(len(transport.inferences), 1)
        self.assertEqual(result["failed_stage"], "preflight")
        self.assertEqual(result["trials"], [])
        self.assertEqual(list(out.glob("t*/live_model_emotion.json")), [])

    def test_incomplete_appraisal_has_no_state_write_or_answers(self):
        code, result, transport, out, _ = self.execute("incomplete_appraisal")
        self.assertEqual(code, 2)
        self.assertEqual(result["error_type"], "incomplete_response")
        self.assertEqual(len(transport.inferences), 2)
        self.assertEqual(list(out.glob("t*/live_model_emotion.json")), [])

    def test_invalid_quote_has_no_state_write_or_answers(self):
        code, result, transport, out, _ = self.execute("invalid_appraisal")
        self.assertEqual(code, 2)
        self.assertEqual(result["error_type"], "invalid_appraisal")
        self.assertFalse(result["calls"][-1]["appraisal_valid"])
        self.assertEqual(len(transport.inferences), 2)
        self.assertEqual(list(out.glob("t*/live_model_emotion.json")), [])

    def test_returned_model_mismatch_stops(self):
        code, result, transport, out, _ = self.execute("wrong_model")
        self.assertEqual(code, 2)
        self.assertEqual(result["error_type"], "returned_model_mismatch")
        self.assertEqual(len(transport.inferences), 2)
        self.assertEqual(list(out.glob("t*/live_model_emotion.json")), [])

    def test_source_code_tamper_fails_before_transport(self):
        (self.bundle / "pilot.py").write_text("raise RuntimeError('must never execute')\n")
        transport = fake_transport_factory()
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.runner.run(self.prior, transport_factory=transport)
        self.assertEqual(transport.instances, [])
        self.assertEqual(list((self.bundle / "results").glob("qwen-resume-*")), [])

    def test_symlink_source_refused(self):
        path = self.bundle / "ollama_client.py"
        path.unlink()
        path.symlink_to(PAYLOAD / "ollama_client.py")
        with self.assertRaisesRegex(ValueError, "Symlink"):
            self.runner.validate_source(self.prior)

    def test_modified_cached_evidence_refused(self):
        path = self.prior.parent / "t1-11111111" / "recovered.json"
        data = json.loads(path.read_text())
        data["retrieved"]["items"][0]["text"] = "changed synthetic fact"
        write_json(path, data)
        with self.assertRaisesRegex(ValueError, "differs"):
            self.runner.validate_source(self.prior)

    def test_failed_or_non_synthetic_prior_refused(self):
        for key, value in (("synthetic_only", False), ("core_passed", False), ("production_state_modified", True)):
            original = json.loads(self.prior.read_text())
            modified = dict(original, **{key: value})
            write_json(self.prior, modified)
            with self.assertRaisesRegex(ValueError, "successful, explicitly synthetic"):
                self.runner.validate_source(self.prior)
            write_json(self.prior, original)

    def test_metadata_and_thinking_text_are_filtered(self):
        sentinel = "PRIVATE_CONTENT_MUST_NOT_BE_RECORDED"
        show = self.runner.filter_response("/api/show", {
            "details": {"family": "qwen3", "system": sentinel},
            "capabilities": ["completion"], "thinking": {"values": [False], "default": False},
            "system": sentinel, "template": sentinel, "modelfile": sentinel, "messages": [sentinel],
        })
        self.assertNotIn(sentinel, json.dumps(show))
        chat = self.runner.filter_response("/api/chat", {"message": {"content": "READY", "thinking": sentinel}, "done": True})
        self.assertNotIn(sentinel, json.dumps(chat))
        self.assertEqual(chat["thinking_characters"], len(sentinel))

    def test_strict_json_refuses_duplicate_and_nonfinite(self):
        for text in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.assertRaises(ValueError):
                self.runner.strict_json(text)

    def test_redirect_handler_rejects(self):
        with self.assertRaises(self.runner.PilotStop):
            self.runner.NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://example.com/")

    def test_worker_deadline_kills_only_local_child_without_retry(self):
        process = mock.Mock()
        process.communicate.side_effect = [self.runner.subprocess.TimeoutExpired(["unit-worker"], 1), (b"", b"")]
        with mock.patch.object(self.runner.time, "monotonic", side_effect=itertools.chain([0, 0, 0, 0], itertools.repeat(2))), \
             mock.patch.object(self.runner.subprocess, "Popen", return_value=process) as popen, \
             contextlib.redirect_stdout(io.StringIO()):
            transport = self.runner.Transport(Path(self.tmp.name), {}, lambda: None)
            with self.assertRaises(self.runner.PilotStop) as caught:
                transport.request("/api/chat", {"model": MODEL, "stream": False, "think": False}, stage="unit/deadline", timeout=1)
        self.assertEqual(caught.exception.kind, "client_deadline")
        process.kill.assert_called_once()
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0][1:4], ["-I", "-S", "-B"])

    def worker(self, spec, raw_response):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = raw_response
        opener = mock.Mock()
        opener.open.return_value = response
        stdin = types.SimpleNamespace(buffer=io.BytesIO(json.dumps(spec).encode()))
        with mock.patch.object(self.runner.sys, "stdin", stdin), \
             mock.patch.object(self.runner.urllib.request, "build_opener", return_value=opener) as builder, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            code = self.runner.http_worker()
        return code, json.loads(output.getvalue()), opener, builder, response

    def test_worker_uses_fixed_loopback_without_proxy_and_caps_response(self):
        spec = {"route": "/api/chat", "payload": {"model": MODEL, "stream": False, "think": False}, "timeout": 2}
        code, result, opener, builder, response = self.worker(spec, b'{"model":"qwen3:4b-instruct","done":true,"message":{"content":"READY"}}')
        self.assertTrue(result["ok"])
        self.assertEqual(opener.open.call_args.args[0].full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertIsInstance(builder.call_args.args[1], self.runner.NoRedirect)
        self.assertEqual(response.read.call_args.args[0], self.runner.MAX_BYTES + 1)
        code, result, *_ = self.worker(spec, b"x" * (self.runner.MAX_BYTES + 1))
        self.assertFalse(result["ok"])
        self.assertIn("Response too large", result["error"])

    def test_worker_rejects_external_route_before_network(self):
        code, result, opener, builder, response = self.worker({"route": "https://example.com/", "timeout": 1}, b"{}")
        self.assertFalse(result["ok"])
        builder.assert_not_called()
        opener.open.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

