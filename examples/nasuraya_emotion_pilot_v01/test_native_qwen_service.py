"""Independent native service checks with FAKE proc/API/service data.

No live service query, model inference, restart, or download is executed.
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock
import urllib.error

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("native_service_under_test", HERE / "native_qwen_service.py")
service = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service)
SECRET = "UNIT_PRIVATE_CREDENTIAL_928374"
GROUP = "/system.slice/nasuraya-qwen-local.service"


def runner_info():
    return {"pid": 645589, "start_ticks": 123456, "cgroup": GROUP, "comm": "llama-server",
            "exe_base": "llama-server", "exe_device": 1, "exe_inode": 200}


def listener(host="127.0.0.1", port=18080, inode="300"):
    return {"host": host, "port": port, "state": "0A", "inode": inode, "family": "tcp"}


def private_config():
    return dict(runner_info(), unit_group=GROUP, base_url="http://127.0.0.1:18080",
                port=18080, socket_inode="300", api_key=SECRET)


class NativeServiceTests(unittest.TestCase):
    def test_discovery_separates_selected_private_options_from_public_info(self):
        options = service.selected_options(
            ["llama-server", "--port=18080", "-m", "/private/model/Qwen3-4B.gguf", "--api-key", SECRET],
            {"LLAMA_ARG_PORT": "19999", "UNRELATED_SECRET": "MUST_IGNORE", "LLAMA_ARG_CTX_SIZE": "2048"})
        self.assertEqual(options["port"], "18080")
        self.assertNotIn("MUST_IGNORE", json.dumps(options))
        with mock.patch.object(service, "unit_info", return_value={"ControlGroup": GROUP, "MainPID": "645589"}), \
             mock.patch.object(service, "select_runner", return_value=runner_info()), \
             mock.patch.object(service, "process_options", return_value=options), \
             mock.patch.object(service, "process_info", return_value=runner_info()), \
             mock.patch.object(service, "socket_records", return_value=[listener()]), \
             mock.patch.object(service.os, "stat", return_value=types.SimpleNamespace(st_ino=1)), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            public, private = service.discover()
        self.assertEqual(private["api_key"], SECRET)
        self.assertTrue(public["auth_configured"])
        self.assertEqual(public["model_file_basename"], "Qwen3-4B.gguf")
        self.assertNotIn(SECRET, json.dumps(public) + output.getvalue())
        self.assertNotIn("/private/model", json.dumps(public))
        self.assertNotIn("ollama", json.dumps(public).lower())

    def test_endpoint_requires_one_owned_port_and_loopback_route(self):
        base, selected = service.select_endpoint([listener(host="0.0.0.0")])
        self.assertEqual(base, "http://127.0.0.1:18080")
        for records, configured in (([], None), ([listener(), listener(port=18081)], None),
                                    ([listener(host="192.0.2.1")], None), ([listener()], "not-a-port"),
                                    ([listener()], "18081")):
            with self.subTest(records=records, configured=configured), self.assertRaises(service.Stop):
                service.select_endpoint(records, configured)

    def test_socket_records_distinguish_owners_and_reject_shared_port(self):
        table = ("sl local_address rem_address st tx_queue rx tr uid timeout inode\n"
                 "0: 0100007F:46A0 00000000:0000 0A 00000000:00000000 00:0 00000000 1000 0 300\n"
                 "1: 0100007F:46A1 00000000:0000 0A 00000000:00000000 00:0 00000000 1000 0 999\n")
        entries = mock.MagicMock()
        entries.__enter__.return_value = [types.SimpleNamespace(path="/proc/645589/fd/7")]
        with mock.patch.object(service.os, "scandir", return_value=entries), \
             mock.patch.object(service.os, "readlink", return_value="socket:[300]"), \
             mock.patch.object(service.Path, "exists", side_effect=lambda: True), \
             mock.patch.object(service, "read_text", side_effect=lambda p, limit: table if str(p).endswith("/tcp") else "header\n"):
            rows = service.socket_records(645589)
        self.assertEqual(rows, [dict(listener(), owned=True), dict(listener(port=18081, inode="999"), owned=False)])
        self.assertEqual(service.select_endpoint(rows)[0], "http://127.0.0.1:18080")
        competing = rows + [dict(listener(host="0.0.0.0", inode="998"), owned=False)]
        with self.assertRaises(service.Stop) as caught:
            service.select_endpoint(competing)
        self.assertEqual(caught.exception.kind, "listener_owner_ambiguous")

    def test_stale_process_or_socket_identity_is_rejected(self):
        for field, value in (("start_ticks", 654321), ("cgroup", "/other.slice/unknown.service"),
                             ("exe_inode", 201), ("comm", "other-server")):
            changed = dict(runner_info(), **{field: value})
            with self.subTest(field=field), \
                 mock.patch.object(service, "process_info", return_value=changed), \
                 mock.patch.object(service, "socket_records", return_value=[listener()]), \
                 self.assertRaises(service.Stop):
                service.verify_config(private_config())
        with mock.patch.object(service, "process_info", return_value=runner_info()), \
             mock.patch.object(service, "socket_records", return_value=[listener(inode="301")]), \
             mock.patch.object(service.os, "stat", return_value=types.SimpleNamespace(st_ino=1)), \
             self.assertRaises(service.Stop) as caught:
            service.verify_config(private_config())
        self.assertEqual(caught.exception.kind, "listener_identity_changed")
        with mock.patch.object(service, "process_info", return_value=runner_info()), \
             mock.patch.object(service, "socket_records", return_value=[listener()]), \
             mock.patch.object(service.os, "stat", side_effect=[types.SimpleNamespace(st_ino=1), types.SimpleNamespace(st_ino=2)]), \
             self.assertRaises(service.Stop):
            service.verify_config(private_config())

    def test_auth_rejects_header_injection_and_nonregular_sources(self):
        for value in ("", "leading\nnewline", "contains space", "nonascii-\u06cc"):
            # Empty first key is an explicitly configured but unusable credential.
            options = {"key": value or ",second-key"}
            with self.subTest(value=value), self.assertRaises(service.Stop) as caught:
                service.auth_key(options, os.getpid())
            self.assertNotIn(value if value else "second-key", str(caught.exception))
        with tempfile.TemporaryDirectory(prefix="native-auth-unit-") as temp:
            keyfile = Path(temp) / "key.txt"
            keyfile.write_text("# unit fixture\n" + SECRET + "\n")
            key, source = service.auth_key({"key_file": str(keyfile)}, os.getpid())
            self.assertEqual(key, SECRET)
            self.assertEqual(source, "configured_file")
            fifo = Path(temp) / "key-fifo"
            os.mkfifo(fifo, 0o600)
            with self.assertRaises(service.Stop) as caught:
                service.auth_key({"key_file": str(fifo)}, os.getpid())
            self.assertEqual(caught.exception.kind, "key_file_invalid")

    def worker(self, route, payload=None, raw=None, error=None, config=None):
        request = {"config": config or private_config(), "route": route, "payload": payload, "timeout": 2}
        stdin = types.SimpleNamespace(buffer=io.BytesIO(json.dumps(request).encode()))
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = raw or b'{"status":"ok"}'
        opener = mock.Mock()
        opener.open.side_effect = error
        opener.open.return_value = response
        with mock.patch.object(service.sys, "stdin", stdin), \
             mock.patch.object(service, "verify_config", return_value=True) as verify, \
             mock.patch.object(service.urllib.request, "build_opener", return_value=opener) as builder, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            service.http_worker()
        return json.loads(output.getvalue()), output.getvalue(), opener, builder, verify

    def test_private_bearer_is_not_echoed_and_error_body_is_discarded(self):
        raw = json.dumps({"data": [{"id": "native-qwen", "meta": {"n_ctx_train": 4096}, "template": "PRIVATE_TEMPLATE"}]}).encode()
        result, output, opener, builder, verify = self.worker("/v1/models", raw=raw)
        self.assertTrue(result["ok"])
        req = opener.open.call_args.args[0]
        self.assertEqual(req.full_url, "http://127.0.0.1:18080/v1/models")
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + SECRET)
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertNotIn(SECRET, output)
        self.assertNotIn("PRIVATE_TEMPLATE", output)
        malicious = json.dumps({"data": [{"id": "model-" + SECRET}]}).encode()
        result, output, *_ = self.worker("/v1/models", raw=malicious)
        self.assertEqual(result["kind"], "credential_echo_rejected")
        self.assertNotIn(SECRET, output)
        body = io.BytesIO(json.dumps({"error": "Invalid key " + SECRET}).encode())
        failure = urllib.error.HTTPError("http://127.0.0.1:18080/v1/models", 401, SECRET, {}, body)
        result, output, *_ = self.worker("/v1/models", error=failure)
        self.assertEqual(result["kind"], "http_error")
        self.assertIn("401", result["error"])
        self.assertNotIn(SECRET, output)

    def test_worker_rejects_external_endpoint_or_unbounded_request(self):
        cases = [("/v1/models", None, dict(private_config(), base_url="http://example.com:8080")),
                 ("/other", None, private_config()),
                 ("/health", {}, private_config()),
                 ("/v1/chat/completions", {"model": "native-qwen", "stream": False, "max_tokens": 257}, private_config())]
        for route, payload, config in cases:
            with self.subTest(route=route, payload=payload):
                result, output, opener, *_ = self.worker(route, payload, config=config)
                self.assertFalse(result["ok"])
                opener.open.assert_not_called()
                self.assertNotIn(SECRET, output)

    def test_native_response_keeps_true_model_identity_and_drops_reasoning(self):
        raw = {"model": "native-different-model", "choices": [{"finish_reason": "stop", "message": {
            "content": "READY", "reasoning_content": "PRIVATE_REASONING", "tool_calls": []}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "private": "PRIVATE_PROMPT"}}
        result = service.filter_response("/v1/chat/completions", raw)
        self.assertEqual(result["model"], "native-different-model")
        self.assertNotIn("PRIVATE_REASONING", json.dumps(result))
        self.assertNotIn("PRIVATE_PROMPT", json.dumps(result))
        self.assertEqual(result["reasoning_characters"], len("PRIVATE_REASONING"))
        # The driver must validate this native ID, never rewrite it as an Ollama tag/digest.
        self.assertNotIn("ollama", json.dumps(result).lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
