"""Focused tests using FAKE journal/proc/API data; no live Qwen evidence."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("passive_diagnostic_under_test", HERE / "ollama_readonly_diagnostic.py")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)


def journal(messages):
    return b"\n".join(json.dumps({
        "MESSAGE": message, "__REALTIME_TIMESTAMP": str(1_797_000_000_000_000 + i * 1_000_000),
    }).encode() for i, message in enumerate(messages))


class PassiveDiagnosticTests(unittest.TestCase):
    def test_source_confirmed_v04016_messages_classify(self):
        # Expected literals were checked in Ollama v0.40.16 source, not observed server logs.
        messages = [
            'level=INFO msg="starting llama-server" cmd="PRIVATE_COMMAND"',
            'level=INFO msg="loading model via llama-server"',
            'level=INFO msg="waiting for llama-server to start responding"',
            'level=INFO msg="waiting for llama-server to become available"',
            'level=INFO msg="llama-server started in 12.34 seconds"',
            'level=ERROR msg="llama-server terminated"',
            'level=ERROR msg="llama-server process no longer running"',
            'level=INFO msg="client connection closed before llama-server finished loading, aborting load"',
            'level=INFO msg="aborting chat request due to client closing the connection"',
            'level=ERROR msg="llama-server chat error"',
        ]
        result = diag.classify_journal(journal(messages))
        self.assertEqual(result["query"], "ok")
        self.assertEqual(result["parsed_msg"], len(messages))
        counts = {event["label"]: event["count"] for event in result["events"]}
        self.assertEqual(sum(counts.values()), len(messages))
        self.assertEqual(counts.get("runner_wait"), 2)
        self.assertEqual(counts.get("runner_ready"), 1)
        self.assertNotIn("other_error", counts)

    def test_prompt_text_is_not_runner_evidence_or_reported(self):
        sentinel = "PRIVATE_PROMPT_ENV_COMMAND"
        data = journal([
            'level=INFO msg="unrelated metadata" prompt="starting llama-server ' + sentinel + '"',
            'level=INFO msg="unrelated metadata" prompt="user wrote level=ERROR as text ' + sentinel + '"',
            'level=INFO prompt="waiting for llama-server to become available ' + sentinel + '"',
            'level=INFO msg="starting llama-server" cmd="' + sentinel + '" env="' + sentinel + '"',
        ])
        result = diag.classify_journal(data)
        self.assertEqual(sum(x["count"] for x in result["events"]), 1)
        self.assertNotIn(sentinel, json.dumps(result))
        for event in result["events"]:
            self.assertEqual(set(event), {"label", "count", "last_utc"})

    def test_error_causes_are_fixed_labels_from_error_field_only(self):
        sentinel = "PRIVATE_ERROR_PATH_AND_PROMPT"
        fake_prompt = json.dumps('user wrote error="illegal instruction" and level=ERROR ' + sentinel)
        result = diag.classify_journal(journal([
            'level=ERROR msg="llama-server chat error" error="illegal instruction ' + sentinel + '"',
            'level=ERROR msg="llama-server terminated" error="cannot allocate memory ' + sentinel + '"',
            'level=INFO msg="loading model via llama-server" error="context deadline exceeded"',
            'level=INFO msg="unrelated metadata" prompt=' + fake_prompt,
        ]))
        counts = {event["label"]: event["count"] for event in result["events"]}
        self.assertEqual(counts["illegal_instruction"], 1)
        self.assertEqual(counts["out_of_memory"], 1)
        self.assertEqual(counts["load_timeout"], 1)
        self.assertEqual(result["error_rows"], 2)
        self.assertNotIn("other_error", counts)
        self.assertNotIn(sentinel, json.dumps(result))

    def test_journal_failure_or_no_events_never_means_healthy(self):
        for status in ("unavailable", "timeout", "nonzero_exit", "output_limit"):
            value = diag.classify_journal(journal(['msg="llama-server started in 2 seconds"']), status)
            self.assertEqual(value["query"], status)
            self.assertEqual(value["events"], [])
            self.assertEqual(value["parsed_msg"], 0)
        self.assertEqual(diag.classify_journal(b"")["events"], [])
        with mock.patch.object(diag, "command", return_value=("nonzero_exit", b"")), \
             mock.patch.object(diag, "cpu_memory", return_value={}), \
             mock.patch.object(diag, "processes", return_value={}), \
             mock.patch.object(diag.signal, "signal"), mock.patch.object(diag.signal, "alarm"), \
             mock.patch.object(diag.sys, "argv", ["diagnostic"]), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            diag.main()
        final = json.loads(output.getvalue().split("END=", 1)[1].strip())
        self.assertEqual(final["health_conclusion"], "not_assessed")
        self.assertIn('"query":"nonzero_exit"', output.getvalue())

    def test_service_fields_do_not_reveal_environment_or_commands(self):
        sentinel = "PRIVATE_SERVICE_SECRET"
        fake = ("ActiveState=active\nSubState=running\nMainPID=123\nResult=success\n"
                "ControlGroup=/system.slice/ollama.service\nEnvironment=" + sentinel +
                "\nExecStart=" + sentinel + "\nDescription=" + sentinel + "\n").encode()
        with mock.patch.object(diag, "command", return_value=("ok", fake)) as command:
            result, group = diag.service()
        self.assertNotIn(sentinel, json.dumps(result))
        self.assertEqual(group, "/system.slice/ollama.service")
        argv = command.call_args.args[0]
        self.assertEqual(argv[:3], ["/usr/bin/systemctl", "show", "ollama.service"])
        self.assertNotIn("Environment", argv[-1])
        self.assertNotIn("ExecStart", argv[-1])

    def test_process_collector_never_reads_cmdline_or_environ(self):
        fields = ["0"] * 22
        fields[0], fields[1], fields[11], fields[12], fields[19], fields[21] = "S", "1", "10", "20", "100", "50"
        allowed = {"/proc/uptime": "1000 0", "/proc/123/comm": "ollama\n",
                   "/proc/123/stat": "123 (ollama) " + " ".join(fields), "/proc/123/wchan": "futex_wait_queue"}
        seen = []
        def fake_read(path, *args):
            path = str(path); seen.append(path)
            self.assertIn(path, allowed)
            return allowed[path]
        entries = mock.MagicMock()
        entries.__enter__.return_value = [types.SimpleNamespace(name="123", path="/proc/123")]
        with mock.patch.object(diag, "read", side_effect=fake_read), \
             mock.patch.object(diag.os, "scandir", return_value=entries), \
             mock.patch.object(diag.os, "sysconf", side_effect=lambda key: 100 if key == "SC_CLK_TCK" else 4096):
            result = diag.processes()
        self.assertEqual(result["items"][0]["name"], "ollama")
        self.assertTrue(all("environ" not in p and "cmdline" not in p for p in seen))

    def test_api_is_only_fixed_readonly_ps_and_filters_other_fields(self):
        sentinel = "PRIVATE_API_CONTENT"
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"models": [{"name": "qwen3:4b-instruct", "digest": "a" * 64,
            "size": 1, "size_vram": 0, "context_length": 1024, "system": sentinel, "prompt": sentinel,
            "template": sentinel, "messages": [sentinel]}]}).encode()
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.object(diag.urllib.request, "build_opener", return_value=opener) as builder:
            result = diag.api_ps_worker()
        self.assertEqual(result["query"], "ok")
        self.assertEqual(opener.open.call_args.args, ("http://127.0.0.1:11434/api/ps",))
        self.assertNotIn("data", opener.open.call_args.kwargs)
        self.assertEqual(builder.call_args.args[0].proxies, {})
        with self.assertRaises(ValueError):
            builder.call_args.args[1].redirect_request(None, None, 302, "Found", {}, "https://example.com/")
        self.assertNotIn(sentinel, json.dumps(result))

    def test_main_invokes_only_fixed_readonly_commands(self):
        calls = []
        def fake_command(argv, **kwargs):
            calls.append(argv)
            return "nonzero_exit", b""
        with mock.patch.object(diag, "command", side_effect=fake_command), \
             mock.patch.object(diag, "cpu_memory", return_value={}), \
             mock.patch.object(diag, "processes", return_value={}), \
             mock.patch.object(diag.signal, "signal"), mock.patch.object(diag.signal, "alarm"), \
             mock.patch.object(diag.sys, "argv", ["diagnostic"]), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            diag.main()
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][:3], ["/usr/bin/systemctl", "show", "ollama.service"])
        self.assertEqual(calls[1][1:4], ["-I", "-S", "-B"])
        self.assertEqual(calls[1][-1], "--api-ps")
        self.assertEqual(calls[2][:3], ["/usr/bin/journalctl", "-u", "ollama.service"])
        self.assertIn("--output-fields=MESSAGE,__REALTIME_TIMESTAMP", calls[2])
        self.assertTrue(all("restart" not in cmd and "stop" not in cmd and "pull" not in cmd for cmd in calls))
        self.assertIn('"inference":false', output.getvalue())
        self.assertIn('"writes":false', output.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
