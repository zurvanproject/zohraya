"""Synthetic fake-transport unit tests; never evidence of live model inference."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


driver = load("unit_native_driver", "native_qwen_resume.py")
fixture_module = load("unit_original_fixtures", "test_qwen_resume.py")
helper = driver.load_sibling("unit_pinned_helper", "qwen_resume.py", driver.HELPER_SHA)
MODEL = "qwen-native-unit"
SECRET = "LOCAL_ONLY_AUTH_SECRET_SENTINEL"


def fake_service(mode="success"):
    state = types.SimpleNamespace(inferences=[], metadata=[], discoveries=0)
    class Transport:
        def __init__(self, out, report, save, config):
            self.report, self.save = report, save
            assert config["api_key"] == SECRET
        def request(self, route, payload=None, stage="metadata", timeout=120):
            self.report["current_stage"] = stage
            if route == "/health":
                state.metadata.append(route); return {"status": "ok"}, 0.001
            if route == "/v1/models":
                state.metadata.append(route)
                models = [{"id": "mistral-unit" if mode == "non_qwen" else MODEL, "object": "model", "meta": {"n_ctx_train": 4096}}]
                if mode == "multiple_models":
                    models.append({"id": "qwen-second", "object": "model"})
                return {"data": models}, 0.001
            if route != "/v1/chat/completions":
                raise AssertionError("Unexpected route")
            state.inferences.append((payload, stage))
            n = len(state.inferences)
            if (mode == "first_timeout" and n == 1) or (mode == "late_timeout" and n == 4):
                raise helper.PilotStop("client_deadline", SECRET, 120.0)
            if mode == "http_error" and n == 1:
                error = helper.PilotStop("http_error", SECRET, 0.01); error.http_status = 401; raise error
            text = payload["messages"][-1]["content"]
            if n == 1:
                content = "READY"
            else:
                user = json.loads(text)
                if "message" in user:
                    quote = "invented quote" if mode == "bad_quote" else user["message"]
                    content = json.dumps({"event_type": "emotional_milestone", "quote": quote, "P": 0.5, "A": 0.4, "D": 0.6}, ensure_ascii=False)
                    if mode == "duplicate_json":
                        content = content[:-1] + ', "P": 0.8}'
                else:
                    evidence = user["user_evidence"]
                    known = bool(evidence) and "رنگ" not in user["question"]
                    answer = re.search(r"گل-[0-9a-f]+", evidence[0]["text"]).group(0) if known else None
                    content = json.dumps({"answer": answer, "unknown": not known,
                                          "evidence_ids": [evidence[0]["evidence_id"]] if known else []}, ensure_ascii=False)
            return {"model": "other-native-model" if mode == "wrong_model" and n == 2 else MODEL,
                    "choices": [{"index": 0, "finish_reason": "length" if mode == "incomplete" and n == 2 else "stop",
                                 "message": {"content": content}, "tool_calls_present": mode == "tool_call" and n == 2}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40},
                    "reasoning_characters": 0}, 0.001
    def discover():
        state.discoveries += 1
        if mode == "discovery_error":
            raise helper.PilotStop("auth_not_verified", SECRET)
        return ({"unit": "nasuraya-qwen-local.service", "pid": 645589, "start_ticks": 12345,
                 "base_url": "http://127.0.0.1:8080", "model_file_basename": "mistral.gguf" if mode == "non_qwen" else "Qwen3-4B.gguf",
                 "alias": MODEL, "auth_configured": True, "context_option": "4096", "extra_private": SECRET},
                {"api_key": SECRET})
    return types.SimpleNamespace(discover=discover, Transport=Transport, state=state)


class NativeDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bundle, self.prior = fixture_module.make_prior_fixture(Path(self.temp.name))
        self.before = fixture_module.hashes(self.bundle)
    def tearDown(self):
        self.temp.cleanup()
    def execute(self, mode="success", discover_only=False):
        service = fake_service(mode)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = driver.run(self.prior, service=service, helper=helper, discover_only=discover_only)
        reports = list((self.bundle / "results").glob("native-qwen-*/report.json"))
        self.assertEqual(len(reports), 1)
        text = reports[0].read_text()
        self.assertNotIn(SECRET, text + output.getvalue())
        for path, digest in self.before.items():
            self.assertEqual(hashlib.sha256((self.bundle / path).read_bytes()).hexdigest(), digest)
        return code, json.loads(text), service.state, output.getvalue()

    def test_complete_native_replay_uses_original_phase_and_preserves_prior(self):
        code, report, state, output = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual(report["qwen_status"], "passed")
        self.assertEqual(len(state.inferences), 16)
        self.assertEqual(len(report["trials"]), 3)
        for trial in report["trials"]:
            self.assertEqual(len(trial["result"]["checks"]), 6)
            self.assertTrue(all(trial["result"]["checks"].values()))
        self.assertEqual(report["backend"], "native_llama_cpp")
        self.assertIsNone(report["original_weights_match"])
        self.assertFalse(report["ollama_retested"])
        self.assertFalse(report["core_rerun"])
        self.assertFalse(report["new_memory_retrieval_executed"])
        self.assertTrue(report["source_inputs_unchanged"])
        self.assertIn("SERVICE=", output)
        self.assertNotIn("extra_private", report["service"])

    def test_native_payload_has_schema_and_explicit_budgets_without_ollama_options(self):
        _, _, state, _ = self.execute()
        first = state.inferences[0][0]
        self.assertEqual(first["max_tokens"], 32)
        self.assertNotIn("response_format", first)
        for payload, _ in state.inferences:
            self.assertFalse(payload["stream"])
            self.assertEqual(payload["temperature"], 0)
            self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})
            self.assertEqual(payload["reasoning_effort"], "none")
            self.assertNotIn("options", payload)
            self.assertNotIn("think", payload)
            self.assertNotIn("keep_alive", payload)
        for payload, _ in state.inferences[1:]:
            self.assertEqual(payload["max_tokens"], 256)
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])

    def test_first_timeout_is_retained_and_never_retried(self):
        code, report, state, _ = self.execute("first_timeout")
        self.assertEqual(code, 2)
        self.assertEqual(report["failed_stage"], "preflight")
        self.assertEqual(len(state.inferences), 1)
        self.assertEqual(report["calls"][0]["seconds"], 120.0)

    def test_late_timeout_keeps_all_prior_receipts_and_stops(self):
        code, report, state, _ = self.execute("late_timeout")
        self.assertEqual(code, 2)
        self.assertEqual(len(state.inferences), 4)
        self.assertEqual([x["status"] for x in report["calls"]], ["completed", "completed", "completed", "error"])
        self.assertTrue(report["calls"][2]["grade"]["pass"])
        self.assertEqual(report["trials"][0]["status"], "incomplete")

    def test_invalid_appraisal_or_duplicate_json_never_writes_live_state(self):
        for mode in ("bad_quote", "duplicate_json"):
            with self.subTest(mode=mode):
                with tempfile.TemporaryDirectory() as folder:
                    bundle, prior = fixture_module.make_prior_fixture(Path(folder))
                    service = fake_service(mode)
                    with contextlib.redirect_stdout(io.StringIO()):
                        code = driver.run(prior, service=service, helper=helper)
                    self.assertEqual(code, 2)
                    self.assertEqual(len(service.state.inferences), 2)
                    self.assertEqual(list(bundle.glob("results/native-qwen-*/*/live_model_emotion.json")), [])

    def test_incomplete_wrong_model_and_tools_never_pass(self):
        for mode in ("incomplete", "wrong_model", "tool_call"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                _, prior = fixture_module.make_prior_fixture(Path(folder))
                service = fake_service(mode)
                with contextlib.redirect_stdout(io.StringIO()):
                    code = driver.run(prior, service=service, helper=helper)
                self.assertEqual(code, 2)
                self.assertEqual(len(service.state.inferences), 2)

    def test_ambiguous_or_non_qwen_runtime_never_generates(self):
        for mode in ("multiple_models", "non_qwen"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                _, prior = fixture_module.make_prior_fixture(Path(folder))
                service = fake_service(mode)
                with contextlib.redirect_stdout(io.StringIO()):
                    code = driver.run(prior, service=service, helper=helper)
                self.assertEqual(code, 2)
                self.assertEqual(service.state.inferences, [])

    def test_discovery_only_never_generates(self):
        code, report, state, _ = self.execute(discover_only=True)
        self.assertEqual(code, 0)
        self.assertEqual(report["qwen_status"], "not_run_discovery_only")
        self.assertEqual(state.inferences, [])

    def test_auth_failure_and_http_status_remain_safe_and_actionable(self):
        code, report, state, _ = self.execute("http_error")
        self.assertEqual(code, 2)
        self.assertEqual(report["http_status"], 401)
        self.assertEqual(report["calls"][0]["http_status"], 401)
        self.assertEqual(len(state.inferences), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
