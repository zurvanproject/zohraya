#!/usr/bin/env python3
"""Stage a pinned recovery on a fresh Linux host. Never starts a service."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from nasu_verify_restored_snapshot import verify


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(where, *args):
    env = dict(PATH=os.environ["PATH"], HOME=str(where), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args],
                          cwd=where, env=env, check=True, capture_output=True,
                          timeout=1800).stdout.decode().strip()


def restore(snapshot, raw):
    require(re.fullmatch("[a-f0-9]{64}", snapshot), "full snapshot ID required")
    require(os.getenv("RESTIC_REPOSITORY"), "repository missing")
    key = Path(os.environ["RESTIC_PASSWORD_FILE"])
    mode = key.lstat()
    require(stat.S_ISREG(mode.st_mode) and not mode.st_mode & 0o077
            and mode.st_uid == os.geteuid() and mode.st_size, "private key file required")
    env = os.environ.copy()
    for name in ("RESTIC_PASSWORD", "RESTIC_PASSWORD_COMMAND", "RESTIC_REPOSITORY_FILE"):
        env.pop(name, None)
    subprocess.run(["restic", "restore", snapshot, "--target", str(raw)],
                   check=True, timeout=14400, env=env, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    found = []
    for path in raw.rglob("*"):
        require(not path.is_symlink() and (path.is_dir() or path.is_file()),
                "unexpected file type")
        if path.is_file():
            found.append(path)
    require(found and len({p.parent for p in found}) == 1, "expected one flat backup")
    return found[0].parent


def stage(args):
    dest = args.destination.absolute()
    require(not os.path.lexists(dest), "destination already exists")
    require(not set(str(dest)) & set("?#%"), "unsafe SQLite URI path")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".shell-") as tmp:
        work = Path(tmp)
        payload = work / "payload"
        payload.mkdir(mode=0o700)
        data = payload / "snapshot"
        if args.source:
            source = args.source
            require(source.is_dir() and not source.is_symlink(), "invalid source")
            require(all(p.is_file() and not p.is_symlink() for p in source.iterdir()),
                    "flat regular files required")
            shutil.copytree(source, data, copy_function=shutil.copyfile)
        else:
            raw = work / "restore"
            raw.mkdir()
            restore(args.snapshot, raw).rename(data)
        manifest = json.loads((data / "manifest.json").read_text())
        require(set(p.name for p in data.iterdir()) ==
                set(manifest["files_sha256"]) | {"manifest.json"}, "unexpected files")
        created = datetime.fromisoformat(manifest["created_utc"].replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - created).total_seconds()
        require(0 < args.max_age_hours and -300 <= age <= args.max_age_hours * 3600,
                "snapshot outside freshness window")
        report = verify(data)
        bundle = str(data / "zohraya.bundle")
        code = payload / "code"
        git(payload, "init", "--template=", "-q", "code")
        git(code, "bundle", "verify", bundle)
        head, ref = git(code, "bundle", "list-heads", bundle, "HEAD").split()
        require(ref == "HEAD" and re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", head), "missing HEAD")
        git(code, "fetch", "--no-tags", bundle, "HEAD")
        git(code, "fsck", "--full", "--strict", "FETCH_HEAD")
        git(code, "checkout", "--detach", head)
        require(git(code, "rev-parse", "HEAD") == head, "code mismatch")
        report.update(status="STAGED_INACTIVE", commit=head, snapshot_id=args.snapshot,
                      created_utc=created.isoformat(), activation=False)
        (payload / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
        # Reserve a new directory exclusively. No existing path is ever removed.
        dest.mkdir(mode=0o700)
        try:
            payload.rename(dest)
        except BaseException:
            dest.rmdir()
            raise
        return report


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", help="full restic ID from a trusted repository")
    source.add_argument("--source", type=Path, help="trusted restored manifest directory")
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--max-age-hours", type=int, default=48)
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args), sort_keys=True))
    except Exception as exc:
        # Never echo credential-bearing paths or subprocess output.
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps(dict(status="STOPPED", reason=reason)), file=sys.stderr)
        sys.exit(2)
