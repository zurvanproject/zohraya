"""Synthetic contracts for private-packet continuity; never call a real model."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import fcntl
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "tools" / "nasu_zurvan_perspective.py"
SPEC = importlib.util.spec_from_file_location("nasu_zurvan_perspective_tested", SOURCE)
lab = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = lab
SPEC.loader.exec_module(lab)


def synthetic_packet(marker="PRIVATE_PACKET_A", revision="test_v1", prefix="test"):
    """Every statement below is a synthetic fixture, not a person's belief."""
    kinds = (
        ("core", "project_canon", "project_record"),
        ("quote", "founder_quote", "verbatim"),
        ("interpretation", "assistant_interpretation", "authored"),
        ("question", "assistant_question", "authored"),
    )
    return {
        "schema_version": 1,
        "profile_id": "synthetic_profile",
        "revision": revision,
        "language": "fa",
        "entries": [
            {
                "id": prefix + "_" + suffix,
                "kind": kind,
                "text": marker + " متن ساختگی برای آزمون پیوستگی و انتساب منبع است.",
                "source": marker + "_SOURCE: synthetic test fixture only",
                "wording": wording,
                "visibility": "private",
                "themes": ["time", "spirit", "power"],
            }
            for suffix, kind, wording in kinds
        ],
    }


def synthetic_response(source_id="test_core"):
    text = "PRIVATE_RESPONSE_SENTINEL این پاسخ فقط یک دادهٔ ساختگی برای آزمون است."
    result = {
        field: text
        for field in (
            "perspective", "question", "critique", "response", "decision",
            "cost", "revision_condition", "continuity",
        )
    }
    result["source_ids"] = [source_id]
    return result


class PerspectiveContinuityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.packet_path = self.root / "private-packet.json"
        self.state_path = self.root / "state" / "perspective.sqlite3"
        self.packet = synthetic_packet()
        self.write_packet(self.packet)

    def write_packet(self, packet):
        raw = json.dumps(packet, ensure_ascii=False, indent=2) + "\n"
        self.packet_path.write_text(raw, encoding="utf-8")
        return raw

    def events(self):
        db = lab.connect(self.state_path, read_only=True)
        try:
            return lab.verify_history(db)
        finally:
            db.close()

    def stored_rows(self):
        db = sqlite3.connect(self.state_path.as_uri() + "?mode=ro", uri=True)
        try:
            return db.execute("SELECT * FROM events ORDER BY seq").fetchall()
        finally:
            db.close()

    def run_day(self, day, infer=None):
        return lab.run(
            self.packet_path, self.state_path,
            infer=infer or (lambda prompt: synthetic_response()), day=day,
        )

    def assert_private_metadata(self, metadata):
        encoded = json.dumps(metadata, ensure_ascii=False)
        for marker in ("PRIVATE_PACKET_A", "PRIVATE_PACKET_B", "PRIVATE_RESPONSE_SENTINEL"):
            self.assertNotIn(marker, encoded)

    def test_packet_digest_covers_exact_input_bytes_and_provenance(self):
        parsed, digest = lab.load_packet(self.packet_path)
        self.assertEqual(parsed, self.packet)
        self.assertEqual(digest, hashlib.sha256(self.packet_path.read_bytes()).hexdigest())
        bad = copy.deepcopy(self.packet)
        bad["entries"][1]["kind"] = "founder_paraphrase"
        # A paraphrase must not acquire the evidential status of a direct quote.
        with self.assertRaises((ValueError, TypeError)):
            lab.validate_packet(bad)

    def test_snapshot_is_committed_before_first_model_attempt(self):
        # CRLF makes accidental newline normalization observable.
        original_bytes = self.packet_path.read_bytes().replace(b"\n", b"\r\n")
        self.packet_path.write_bytes(original_bytes)
        calls = []

        def interrupted(prompt):
            calls.append(prompt)
            persisted = self.events()
            self.assertEqual([event["kind"] for event in persisted], ["snapshot"])
            self.assertEqual(persisted[0]["payload"]["packet_text"].encode("utf-8"),
                             original_bytes)
            raise TimeoutError("synthetic first-call interruption")

        with self.assertRaises(TimeoutError):
            self.run_day("2026-12-01", interrupted)
        self.assertEqual(len(calls), 1)
        self.assertEqual([event["kind"] for event in self.events()], ["snapshot"])

    def test_cross_day_resume_only_finishes_pending_episode_and_preserves_rows(self):
        first_calls = []

        def fail_second(prompt):
            first_calls.append(prompt)
            if len(first_calls) == 2:
                raise TimeoutError("synthetic second-case interruption")
            return synthetic_response()

        with self.assertRaises(TimeoutError):
            self.run_day("2026-12-01", fail_second)
        before = self.stored_rows()
        self.assertEqual(len(before), 2)  # snapshot plus the completed time case
        resumed_calls = []

        def resumed(prompt):
            resumed_calls.append(prompt)
            return synthetic_response()

        result = self.run_day("2026-12-02", resumed)
        after = self.stored_rows()
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(len(resumed_calls), 2)
        self.assertEqual(result["completed_in_episode"], 3)
        self.assertEqual(result["total_reflections"], 3)
        self.assertTrue(result["episode"].startswith("2026-12-01:"))
        reflections = [event for event in self.events() if event["kind"] == "reflection"]
        self.assertEqual([event["payload"]["case_id"] for event in reflections],
                         ["time", "spirit", "power"])
        self.assertEqual(sum(event["kind"] == "snapshot" for event in self.events()), 1)

    def test_changed_packet_cannot_rewrite_pending_prompts_or_source_ids(self):
        original_text = self.packet_path.read_text(encoding="utf-8")
        original_sha = hashlib.sha256(self.packet_path.read_bytes()).hexdigest()
        calls = []

        def change_disk_then_interrupt(prompt):
            calls.append(prompt)
            self.assertIn("PRIVATE_PACKET_A", prompt)
            self.assertNotIn("PRIVATE_PACKET_B", prompt)
            if len(calls) == 1:
                self.write_packet(synthetic_packet(
                    marker="PRIVATE_PACKET_B", revision="test_v2", prefix="replacement"))
                return synthetic_response()
            raise TimeoutError("synthetic interruption after packet replacement")

        with self.assertRaises(TimeoutError):
            self.run_day("2026-12-01", change_disk_then_interrupt)
        before = self.stored_rows()
        resumed = []

        def claim_live_only_source(prompt):
            return synthetic_response("replacement_core")

        with self.assertRaises(ValueError):
            self.run_day("2026-12-02", claim_live_only_source)
        self.assertEqual(self.stored_rows(), before)

        def use_saved_sources(prompt):
            resumed.append(prompt)
            self.assertIn("PRIVATE_PACKET_A", prompt)
            self.assertNotIn("PRIVATE_PACKET_B", prompt)
            return synthetic_response("test_core")

        result = self.run_day("2026-12-02", use_saved_sources)
        self.assertEqual(len(resumed), 2)
        self.assertEqual(result["packet_sha256"], original_sha)
        self.assertEqual(self.stored_rows()[:len(before)], before)
        snapshot = next(event for event in self.events() if event["kind"] == "snapshot")
        self.assertEqual(snapshot["payload"]["packet_text"], original_text)
        self.assertEqual(snapshot["payload"]["packet_sha256"], original_sha)

    def test_completed_packet_and_day_are_idempotent(self):
        self.run_day("2026-12-01")
        before = self.stored_rows()

        def must_not_run(prompt):
            self.fail("The same completed packet and day must not be replayed")

        result = self.run_day("2026-12-01", must_not_run)
        self.assertEqual(result["total_reflections"], 3)
        self.assertEqual(self.stored_rows(), before)

    def test_old_corruption_blocks_new_inference_and_appends(self):
        self.run_day("2026-12-01")
        self.run_day("2026-12-02")
        db = sqlite3.connect(self.state_path)
        try:
            payload = json.loads(db.execute("SELECT payload FROM events WHERE seq=2").fetchone()[0])
            payload["response"]["decision"] = "Tampered synthetic decision whose receipt was not updated."
            db.execute("UPDATE events SET payload=? WHERE seq=2",
                       (json.dumps(payload, ensure_ascii=False),))
            db.commit()
        finally:
            db.close()
        corrupted_rows = self.stored_rows()

        def must_not_run(prompt):
            self.fail("Corrupt historical evidence must block inference")

        with self.assertRaises(ValueError):
            self.events()
        with self.assertRaises(ValueError):
            self.run_day("2026-12-03", must_not_run)
        self.assertEqual(self.stored_rows(), corrupted_rows)

    def test_unknown_attribution_is_rejected_without_recording_reflection(self):
        self.run_day("2026-12-01")
        before = self.stored_rows()

        def false_attribution(prompt):
            return synthetic_response("invented_source")

        with self.assertRaises(ValueError):
            self.run_day("2026-12-02", false_attribution)
        self.assertEqual(self.stored_rows()[:len(before)], before)
        events = self.events()
        self.assertEqual(sum(event["kind"] == "reflection" for event in events), 3)
        self.assertEqual(events[-1]["kind"], "snapshot")

    def test_readonly_status_never_creates_parent_or_database(self):
        missing = self.root / "absent" / "nested" / "not-created.sqlite3"
        result = lab.status(missing)
        self.assertIsInstance(result, dict)
        self.assertFalse(missing.parent.exists())
        self.assertFalse(missing.exists())
        self.assert_private_metadata(result)

    def test_status_and_run_metadata_exclude_private_text_and_label_test_inference(self):
        result = self.run_day("2026-12-01")
        before = self.stored_rows()
        metadata = lab.status(self.state_path)
        self.assertEqual(self.stored_rows(), before)
        self.assert_private_metadata(result)
        self.assert_private_metadata(metadata)
        reflections = [event for event in self.events() if event["kind"] == "reflection"]
        self.assertEqual(len(reflections), 3)
        self.assertTrue(all(event["payload"]["execution_mode"] == "test_inference"
                            for event in reflections))
        self.assertNotIn("local_ollama", result["execution_modes"])
        self.assertIn("test_inference", result["execution_modes"])

    def test_cli_validation_error_does_not_disclose_private_values(self):
        invalid = copy.deepcopy(self.packet)
        invalid["entries"][0]["kind"] = "PRIVATE_INVALID_KIND_SENTINEL"
        self.write_packet(invalid)
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SOURCE), "validate",
             "--packet", str(self.packet_path)],
            text=True, capture_output=True, timeout=10, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        output = result.stdout + result.stderr
        for marker in ("PRIVATE_INVALID_KIND_SENTINEL", "PRIVATE_PACKET_A"):
            self.assertNotIn(marker, output)
        self.assertFalse(self.state_path.exists())

    def test_local_transport_retries_truncated_json_once_without_network(self):
        expected = synthetic_response()
        frames = [
            {"done": True, "done_reason": "stop", "model": lab.MODEL,
             "response": '{"perspective": "unfinished'},
            {"done": True, "done_reason": "stop", "model": lab.MODEL,
             "response": json.dumps(expected, ensure_ascii=False),
             "eval_count": 40, "prompt_eval_count": 100, "total_duration": 1234,
             "private_diagnostic": "PRIVATE_RESPONSE_SENTINEL"},
        ]
        opener = mock.Mock()
        opener.open.side_effect = [
            io.BytesIO(json.dumps(frame, ensure_ascii=False).encode("utf-8"))
            for frame in frames
        ]
        with mock.patch.object(lab.request, "build_opener", return_value=opener):
            response, transport = lab.infer_local("Synthetic transport fixture only", ["test_core"])
        self.assertEqual(response, expected)
        self.assertEqual(transport["attempts"], 2)
        self.assertEqual(opener.open.call_count, 2)
        for call in opener.open.call_args_list:
            req = call.args[0]
            self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/generate")
            self.assertEqual(call.kwargs["timeout"], 240)
            body = json.loads(req.data)
            self.assertEqual(body["model"], lab.MODEL)
            self.assertFalse(body["stream"])
            self.assertIsInstance(body["format"], dict)
        self.assert_private_metadata(transport)

    def test_transport_timeout_is_bounded_and_cli_hides_private_exception(self):
        opener = mock.Mock()
        opener.open.side_effect = TimeoutError("PRIVATE_NETWORK_EXCEPTION_SENTINEL")
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(lab.request, "build_opener", return_value=opener):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = lab.main([
                    "run-local", "--packet", str(self.packet_path),
                    "--state", str(self.state_path),
                ])
        self.assertEqual(result, 1)
        self.assertEqual(opener.open.call_count, 2)
        output = stdout.getvalue() + stderr.getvalue()
        self.assertIn("LOCAL_INFERENCE_FAILED", output)
        self.assertNotIn("PRIVATE_NETWORK_EXCEPTION_SENTINEL", output)
        self.assertNotIn("PRIVATE_PACKET_A", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual([event["kind"] for event in self.events()], ["snapshot"])

    def test_existing_execution_lock_blocks_inference_and_database_creation(self):
        self.state_path.parent.mkdir(mode=0o700)

        def must_not_run(prompt):
            self.fail("A competing run must not reach model inference")

        with (self.state_path.parent / "run.lock").open("w") as owner:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "RUN_ALREADY_ACTIVE"):
                self.run_day("2026-12-01", must_not_run)
        self.assertFalse(self.state_path.exists())


if __name__ == "__main__":
    unittest.main()
