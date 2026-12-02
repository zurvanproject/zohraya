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
                print(dialogue.turn(db, message, infer=infer), flush=True)
            except Exception as exc:
                print("پاسخ کامل ثبت نشد: " + type(exc).__name__, file=sys.stderr)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "chat"))
    args = parser.parse_args()
    system = load_system()
    if args.action == "check":
        result = {"schema": "nasuraya-canon-handoff/1", "profile_version": 2, "principles": 44,
                  "profile_git_blob": PROFILE_BLOB, "system_sha256": hashlib.sha256(system.encode()).hexdigest(),
                  "base_model": MODEL, "check": self_test(system),
                  "live_model_verified": False, "moltbook_runtime_verified": False}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        chat(system)


if __name__ == "__main__":
    main()
