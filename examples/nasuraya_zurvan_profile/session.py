"""Opt-in local dialogue using the pinned v2 canon and existing journal engine.
No remote publication, service change, or autonomous actions.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid

PROFILE_BLOB = "f26db435411e6f362586f99b48000f9b11d1e32c"
PROFILE = Path(__file__).with_name("Modelfile.v2")
MODEL = "qwen3:4b-instruct"


def load_system(path=PROFILE):
    raw = Path(path).read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if blob != PROFILE_BLOB:
        raise ValueError("unreviewed_profile")
    text = raw.decode("utf-8")
    system = text.split('SYSTEM """\n', 1)[1].removesuffix('"""\n')
    if re.findall(r"^Z(\d{2})\.", system, re.M) != [f"{i:02}" for i in range(1, 45)]:
        raise ValueError("incomplete_profile")
    return system


def bind(system, generate):
    """Preserve appraisal and existing reply instructions; inject only on reply."""
    def infer(instruction, context, fields):
        if "signal" not in fields:
            instruction += "\n\n" + system
        return generate(instruction, context, fields)
    return infer


def self_test(system):
    calls = []
    def scripted(instruction, context, fields):
        calls.append((instruction, context, fields))
        return {"signal": "none"} if "signal" in fields else {"stance": "respond", "reply": "fixture"}
    context = {"conversation_history": [{"turn": 1, "user": "fixture", "assistant": "fixture"}]}
    infer = bind(system, scripted)
    signal = {"signal": {}}
    reply = {"reply": {}, "stance": {}}
    assert infer("appraise", context, signal) == {"signal": "none"}
    assert calls[-1] == ("appraise", context, signal)
    assert infer("reply", context, reply)["reply"] == "fixture"
    assert calls[-1] == ("reply\n\n" + system, context, reply)
    infer("second", context, reply)
    assert calls[-1][0] == "second\n\n" + system
    assert len(calls) == 3
    return {"scripted_calls": 3, "appraisal_unchanged": True, "reply_injected_each_turn": True,
            "original_context_preserved": True, "real_model_calls": 0, "private_db_opened": False}


def journal_binding(system, session_id=None):
    return {"session_id": session_id or uuid.uuid4().hex,
            "profile_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest()}


def check_memory(system):
    """Use actual SQLite/affect/recall implementation, but a scripted model."""
    from tools import nasu_private_dialogue as dialogue
    from contextlib import closing
    seen = []
    first = "کلید آزمایشی زهرایا انار است"
    second = "کلید آزمایشی زهرایا را به بهار اصلاح می‌کنم"
    def scripted(instruction, context, fields):
        if "signal" in fields:
            return {"signal": "none"}
        assert instruction.endswith(system)
        seen.append(context)
        return {"stance": "respond", "reply": "ثبت آزمایشی"}
    a = journal_binding(system, "fixture-a")
    b = journal_binding(system, "fixture-b")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "fixture.sqlite3"
        with closing(dialogue.open_dialogue(path)) as db:
            dialogue.turn(db, first, bind(system, scripted), journal_binding=a)
        with closing(dialogue.open_dialogue(path)) as db:
            dialogue.turn(db, second, bind(system, scripted), journal_binding=b)
            assert seen[-1]["conversation_history"][-1]["source_session"] == "fixture-a"
        with closing(dialogue.open_dialogue(path)) as db:
            dialogue.turn(db, "کلید آزمایشی زهرایا چیست؟",
                          bind(system, scripted), journal_binding=b)
            history = seen[-1]["conversation_history"]
            assert [(x["user"], x["source_session"]) for x in history] == [
                (first, "fixture-a"), (second, "fixture-b")]
            assert all(x["profile_sha256"] == a["profile_sha256"] for x in history)
            assert seen[-1]["journal_binding"] == b
            before = db.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
            bindings = db.execute("SELECT COUNT(*) FROM journal_bindings").fetchone()[0]
            def fail(instruction, context, fields):
                if "signal" in fields:
                    return {"signal": "none"}
                raise ValueError("fixture_inference_failure")
            try:
                dialogue.turn(db, "خطای مصنوعی", bind(system, fail), journal_binding=b)
            except ValueError as exc:
                assert str(exc) == "fixture_inference_failure"
            else:
                raise AssertionError("expected fixture failure")
            assert db.execute("SELECT COUNT(*) FROM turns").fetchone()[0] == before == 3
            assert db.execute("SELECT COUNT(*) FROM journal_bindings").fetchone()[0] == bindings == 3
    return {"scripted_replies": 3, "reopened_journal": True,
            "historical_source_sessions_preserved": True,
            "profile_bound_to_each_turn": True, "failed_turn_rolled_back": True,
            "real_model_calls": 0, "private_db_opened": False}


def private_journal():
    if os.geteuid() == 0:
        raise ValueError("refusing_root_chat")
    parent = Path.home() / ".local/state/nasuraya/zurvan-profile-v2"
    for part in (parent, *parent.parents):
        if part.is_symlink():
            raise ValueError("symlinked_journal_path")
    os.umask(0o077)
    parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    s = parent.stat()
    if s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != 0o700:
        raise ValueError("unsafe_journal_directory")
    target = parent / "dialogue.sqlite3"
    for name in ("dialogue.sqlite3", "dialogue.sqlite3-journal", "dialogue.sqlite3-wal", "dialogue.sqlite3-shm"):
        file = parent / name
        if file.is_symlink():
            raise ValueError("symlinked_journal")
        if file.exists():
            s = file.stat()
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.getuid() or s.st_mode & 0o077:
                raise ValueError("unsafe_journal")
    return target


def chat(system):
    from tools import nasu_private_dialogue as dialogue
    if dialogue.MODEL != MODEL or dialogue.CHAT_URL != "http://127.0.0.1:11434/api/chat":
        raise ValueError("unexpected_model_or_endpoint")
    path = private_journal()
    db = dialogue.open_dialogue(path)
    try:
        infer = bind(system, dialogue.generate)
        binding = journal_binding(system)
        while True:
            try:
                message = input(">>> ").strip()
            except EOFError:
                break
            if message in ("/bye", "/exit"):
                break
            if not message:
                continue
            try:
                print(dialogue.turn(db, message, infer=infer, journal_binding=binding), flush=True)
            except Exception as exc:
                print("پاسخ کامل ثبت نشد: " + type(exc).__name__, file=sys.stderr)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "check-memory", "chat"))
    args = parser.parse_args()
    system = load_system()
    if args.action == "check":
        result = {"schema": "nasuraya-canon-handoff/1", "profile_version": 2, "principles": 44,
                  "profile_git_blob": PROFILE_BLOB, "system_sha256": hashlib.sha256(system.encode()).hexdigest(),
                  "base_model": MODEL, "check": self_test(system),
                  "live_model_verified": False, "moltbook_runtime_verified": False}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    elif args.action == "check-memory":
        print(json.dumps(check_memory(system), ensure_ascii=False, sort_keys=True))
    else:
        chat(system)


if __name__ == "__main__":
    main()
