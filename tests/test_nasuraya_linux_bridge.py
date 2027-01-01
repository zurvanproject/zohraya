"""Network-free relay tests. All receipts, accounts and local state are fixtures."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import types
import unittest
from unittest import mock
import urllib.error
import urllib.parse

from tools import nasuraya_linux_bridge as bridge


def stamp(offset=0):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(number, body, owner=bridge.OWNER, created=None):
    created = created or stamp()
    return {"id": number, "body": body, "user": {"login": owner},
            "created_at": created, "updated_at": created}


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(mock.patch.multiple(bridge, HOME=home, STATE_PATH=home / "state.json",
                                              SEEN_PATH=home / "seen.json"))
        self.issue = {"state": "open", "user": {"login": bridge.OWNER}}
        self.comments = [comment(101, "nasu-linux: sync")]
        self.posts, self.pages = [], []
        self.failure = None
        self.enterContext(mock.patch.object(bridge, "api", self.request))
        self.dispatch = self.enterContext(mock.patch.object(bridge, "dispatch", return_value="exit=0"))

    def request(self, method, path, data=None):
        if path == bridge.ISSUE_PATH:
            return self.issue
        if path == "/user":
            return self.issue["user"]
        if method == "POST":
            self.assertEqual(path, bridge.COMMENTS_PATH)
            if self.failure == "before":
                raise TimeoutError
            posted = comment(5000 + len(self.posts), data["body"])
            self.posts.append(posted)
            self.comments.append(posted)
            if self.failure == "after":
                raise TimeoutError
            return posted
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        self.pages.append(query)
        page = int(query["page"][0])
        if self.failure == "paging" and page == 2:
            raise TimeoutError
        since = query.get("since", [""])[0]
        return [i for i in self.comments if i["updated_at"] > since][(page - 1)*100:page*100]

    def test_post_failed_before_acceptance_only_resends_receipt(self):
        self.failure = "before"
        with self.assertRaises(TimeoutError):
            bridge.poll()
        self.assertEqual(bridge.state_load()["pending"]["result"], "exit=0")
        self.assertEqual(bridge.seen_load(), {"101"})
        for path in (bridge.STATE_PATH, bridge.SEEN_PATH):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.failure = None
        bridge.poll()
        bridge.poll()
        self.dispatch.assert_called_once_with("sync")
        self.assertEqual(len(self.posts), 1)
        self.assertIsNone(bridge.state_load()["pending"])

    def test_post_accepted_but_connection_lost(self):
        self.failure = "after"
        with self.assertRaises(TimeoutError):
            bridge.poll()
        self.failure = None
        bridge.poll()
        self.dispatch.assert_called_once()
        self.assertEqual(len(self.posts), 1)
        self.assertIsNone(bridge.state_load()["pending"])

    def test_crash_in_dispatch_is_indeterminate_even_if_request_removed(self):
        self.dispatch.side_effect = SystemExit
        with self.assertRaises(SystemExit):
            bridge.poll()
        self.comments.clear()
        bridge.poll()
        self.dispatch.assert_called_once()
        self.assertIn("UNKNOWN:", self.posts[0]["body"])
        self.assertNotIn("exit=0", self.posts[0]["body"])

    def test_unavailable_state_prevents_side_effects(self):
        with mock.patch.object(bridge, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                bridge.poll()
        self.dispatch.assert_not_called()
        bridge.SEEN_PATH.write_text('{"not":"a list"}')
        with self.assertRaises(ValueError):
            bridge.poll()
        self.dispatch.assert_not_called()

    def test_failed_seen_write_recovers_reservation(self):
        bridge.save(bridge.SEEN_PATH, [])  # Fail after reservation, not during bootstrap.
        original = bridge.save

        def failed(path, value):
            if path == bridge.SEEN_PATH:
                raise OSError
            original(path, value)

        with mock.patch.object(bridge, "save", side_effect=failed):
            with self.assertRaises(OSError):
                bridge.poll()
        bridge.poll()
        self.dispatch.assert_not_called()
        self.assertEqual(bridge.seen_load(), {"101"})
        self.assertIn("UNKNOWN:", self.posts[0]["body"])

    def test_seen_v1_receipts_old_requests_and_foreign_receipts(self):
        bridge.SEEN_PATH.write_text('[102,"103"]')
        self.comments.extend([comment(102, "nasu-linux: status"), comment(103, "nasu-linux: repo"),
                              comment(104, "nasu-linux: test"), comment(105, "nasu-linux-result request_id=104"),
                              comment(106, "nasu-linux-result request_id=101", "foreign"),
                              comment(107, "nasu-linux: sync", created=stamp(-90000))])
        bridge.poll()
        self.dispatch.assert_called_once_with("sync")
        self.assertEqual(bridge.seen_load(), {"101", "102", "103", "104", "107"})

    def test_exact_unedited_owner_commands_only(self):
        edited = comment(88, "nasu-linux: sync")
        edited["updated_at"] = stamp(-30)
        self.comments = [comment(1, "nasu-linux: test", "foreign"), edited,
                         comment(2, "text\nnasu-linux: sync"), comment(3, "nasu-linux: test; echo"),
                         comment(4, "nasu-linux: help\nnasu-linux: sync"), comment(5, "nasu-linux: arbitrary"),
                         comment(6, "nasu-linux-result request_id=12\nnasu-linux: sync"),
                         comment(7, " NASU-LINUX: HELP ")]
        bridge.poll()
        self.dispatch.assert_called_once_with("help")
        self.assertIn("Bridge transport v2", self.posts[0]["body"])

    def test_issue_state_and_owner_fail_closed(self):
        for state, login in (("closed", bridge.OWNER), ("open", "other")):
            self.issue = {"state": state, "user": {"login": login}}
            with self.assertRaises(RuntimeError):
                bridge.poll()
        self.dispatch.assert_not_called()
        self.assertEqual(self.pages, [])

    def test_legacy_note_is_not_part_of_the_command(self):
        self.comments = [comment(1, "nasu-linux: repo\r\n\r\nNISH checkpoint / check only"),
                         comment(2, "nasu-linux: sync\n\nnasu-linux: test")]
        bridge.poll()
        self.dispatch.assert_called_once_with("repo")

    def test_missing_seen_list_after_bootstrap_fails_closed(self):
        self.comments = [comment(1, "Note")]
        bridge.poll()
        bridge.SEEN_PATH.unlink()
        self.comments.append(comment(2, "nasu-linux: sync"))
        with self.assertRaises(RuntimeError):
            bridge.poll()
        self.dispatch.assert_not_called()

    def test_historical_pages_checkpoint_failure_and_same_second_arrival(self):
        start = stamp(-300)
        self.comments = [comment(n, "archive", created=start) for n in range(1, 736)]
        self.comments.append(comment(800, "nasu-linux: test"))
        self.failure = "paging"
        with self.assertRaises(TimeoutError):
            bridge.poll()
        self.assertIsNone(bridge.state_load()["since"])
        self.dispatch.assert_not_called()
        self.failure = None
        self.pages.clear()
        bridge.poll()
        self.assertEqual(len(self.pages), 8)
        self.pages.clear()
        self.comments.append(comment(801, "nasu-linux: repo", created=self.comments[-1]["created_at"]))
        bridge.poll()
        self.assertEqual(len(self.pages), 1)
        self.assertIn("since", self.pages[0])
        self.assertEqual(self.dispatch.call_args_list, [mock.call("test"), mock.call("repo")])

    def test_long_outage_after_first_sync_does_not_skip_queued_work(self):
        bridge.save(bridge.SEEN_PATH, [])
        bridge.save(bridge.STATE_PATH, {"since": stamp(-200000), "pending": None})
        self.comments = [comment(33, "nasu-linux: repo", created=stamp(-150000))]
        bridge.poll()
        self.dispatch.assert_called_once_with("repo")

    def test_keep_local_allowlist_and_handlers(self):
        legacy = types.SimpleNamespace(COMMAND_RE=re.compile(r"nasu-linux: (custom-status|sync)"),
                                       dispatch=mock.Mock(return_value="local"))
        self.comments.append(comment(102, "nasu-linux: custom-status"))
        self.comments.append(comment(103, "nasu-linux: python"))
        bridge.poll(legacy)
        legacy.dispatch.assert_called_once_with("custom-status")
        self.dispatch.assert_called_once_with("sync")
        self.assertEqual(len(self.posts), 2)

    def test_no_dispatch_during_startup_outage_or_owner_mismatch(self):
        for reply in [TimeoutError(), {"login": "foreign"}]:
            with mock.patch.object(bridge, "api", side_effect=[reply]), mock.patch.object(
                    bridge.os, "geteuid", return_value=1001), mock.patch.object(
                    bridge.sys, "argv", ["bridge"]), mock.patch.object(
                    bridge.time, "sleep", side_effect=KeyboardInterrupt) as sleep:
                with self.assertRaises(KeyboardInterrupt):
                    bridge.main()
                sleep.assert_called_once()
        self.dispatch.assert_not_called()


class ProtocolTests(unittest.TestCase):
    def test_upgrade_pins_the_synchronized_bytes(self):
        source = Path(bridge.__file__)
        upgrade = source.with_name("upgrade_nasuraya_linux_bridge.sh").read_text()
        self.assertIn("expected=" + hashlib.sha256(source.read_bytes()).hexdigest() + "\n", upgrade)
        self.assertIn("ExecStart=/usr/bin/python3 -I -B %s --installed", upgrade)
        self.assertNotIn('rm -- "$old"', upgrade)

    def test_installed_handlers_reject_writable_or_linked_file(self):
        with mock.patch.object(bridge, "INSTALLED") as installed:
            installed.is_symlink.return_value = True
            with self.assertRaises(RuntimeError):
                bridge.installed_handlers()
            installed.is_symlink.return_value = False
            installed.stat.return_value = types.SimpleNamespace(st_uid=0, st_mode=0o666)
            with self.assertRaises(RuntimeError):
                bridge.installed_handlers()

    def test_rate_limit_headers_and_capped_backoff(self):
        error = urllib.error.HTTPError("url", 429, "slow", {"Retry-After": "1000"}, None)
        self.assertGreaterEqual(bridge.retry_delay(error, 1), 1000)
        error.headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "900"}
        with mock.patch.object(bridge.time, "time", return_value=100):
            self.assertGreaterEqual(bridge.retry_delay(error, 1), 801)
        error.headers = {}
        self.assertGreaterEqual(bridge.retry_delay(error, 1), 60)
        self.assertLessEqual(bridge.retry_delay(TimeoutError(), 100), 605)

    def test_oversized_page_and_redirects_rejected(self):
        self.assertIsNone(bridge.NoRedirect().redirect_request(None))
        with mock.patch.object(bridge, "TOKEN_PATH") as token, mock.patch.object(
                bridge.urllib.request, "build_opener") as opener, mock.patch.object(bridge, "MAX_PAGE_BYTES", 8):
            token.read_text.return_value = "fake"
            reader = opener.return_value.open.return_value.__enter__.return_value.read
            reader.return_value = b"123456789"
            with self.assertRaises(ValueError):
                bridge.api("GET", "/user")
            reader.assert_called_once_with(9)

    def test_test_timeout_and_no_raw_output(self):
        result = subprocess.CompletedProcess([], 1, "private output", "private path\nRan 12 tests in 0.420s\nFAILED")
        with mock.patch.object(bridge.subprocess, "run", return_value=result) as run:
            self.assertEqual(bridge.dispatch("test"), "exit=1 tests=12 elapsed=0.420s")
            self.assertEqual(run.call_args.kwargs["timeout"], 240)
            run.side_effect = subprocess.TimeoutExpired("unittest", 240)
            self.assertIn("Timed out", bridge.dispatch("test"))

    def test_repo_no_path_leak_and_sync_guards(self):
        rev = "exit=0\n" + "1" * 40
        clean = ["exit=0\nmain", rev, "exit=0\n"]
        good = "exit=0\nhttps://github.com/" + bridge.REPO + ".git"
        for answers in (["exit=0\nfeature", rev, "exit=0\n"], clean[:2] + ["exit=0\nprivate"],
                        clean + ["exit=0\nhttps://other.invalid/private"]):
            with mock.patch.object(bridge, "command", side_effect=answers) as command:
                result = bridge.sync_main()
                self.assertIn("exit=1", result)
                self.assertNotIn("private", result)
                self.assertNotIn("pull", str(command.call_args_list))
        with mock.patch.object(bridge, "command", side_effect=clean + [good, "exit=0\n"] + clean + [rev]) as run:
            self.assertEqual(bridge.sync_main(), rev + "\nmain=True clean=True")
            self.assertIn(mock.call(["/usr/bin/git", "pull", "--ff-only", "origin", "main"], timeout=90),
                          run.call_args_list)
        with mock.patch.object(bridge, "command", side_effect=clean + [good, "exit=0\n"] + clean + ["different"]):
            self.assertIn("exit=1", bridge.sync_main())


if __name__ == "__main__":
    unittest.main()
