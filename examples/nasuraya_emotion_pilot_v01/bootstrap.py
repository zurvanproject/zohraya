#!/usr/bin/env python3
"""دریافت بستهٔ ثابت و اجرای پایلوت مستقل؛ بدون تغییر سرویس یا پل سرور.

Every payload file is downloaded and verified in memory before any payload
directory is created. Commit and manifest hash are pinned by the publisher.
Only the existing, packaged run_mobinhost.sh is executed after verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import ssl
import stat
import subprocess
import sys
from datetime import datetime, timezone
import urllib.error
import urllib.request


PAYLOAD_COMMIT = "f6147645cb955fbf11b08e8b649e9868b25ad79d"
MANIFEST_SHA256 = "3258a1e85447e151e382571602659836c34f356cee3bc16a36fa396b134b93fc"
HOST = "raw.githubusercontent.com"
REPOSITORY_PATH = "zurvanproject/zohraya"
PAYLOAD_PATH = "examples/nasuraya_emotion_pilot_v01"
MANIFEST_NAME = "PAYLOAD_MANIFEST.json"
EXPECTED_SCHEMA = "nasuraya-emotion-payload/1"
ENTRYPOINT = "run_mobinhost.sh"
MAX_MANIFEST_BYTES = 128_000
MAX_FILE_BYTES = 1_000_000       # Strictly less than this limit.
MAX_TOTAL_BYTES = 2_000_000      # Manifest plus all payload bytes, strictly less.
MAX_FILES = 80
ALLOWED_SUFFIXES = {".py", ".sh", ".json", ".txt", ".md"}
SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")


class BootstrapError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise BootstrapError("HTTP redirects are refused")


def checked_path(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 240:
        raise BootstrapError("Invalid payload path")
    path = PurePosixPath(value)
    if (path.is_absolute() or str(path) != value or "\\" in value
            or any(part in {".", ".."} or not SEGMENT.fullmatch(part) for part in path.parts)):
        raise BootstrapError("Unsafe payload path")
    if path.name != "LICENSE" and path.suffix not in ALLOWED_SUFFIXES:
        raise BootstrapError("Payload file extension is not allowed")
    if value == MANIFEST_NAME:
        raise BootstrapError("Manifest must not include itself as a payload file")
    return value


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BootstrapError("Duplicate JSON key")
        result[key] = value
    return result


def invalid_json_constant(value):
    raise BootstrapError("Nonstandard JSON number")


def fetch(opener, relative_path: str, limit: int) -> bytes:
    # All callers provide a validated path or the constant manifest filename.
    url = f"https://{HOST}/{REPOSITORY_PATH}/{PAYLOAD_COMMIT}/{PAYLOAD_PATH}/{relative_path}"
    request = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream",
        "Accept-Encoding": "identity",
        "User-Agent": "Nasuraya-Synthetic-Pilot-Bootstrap/1",
    })
    with opener.open(request, timeout=25) as response:
        if response.geturl() != url:
            raise BootstrapError("Unexpected response URL")
        length = response.headers.get("Content-Length")
        if length is not None:
            try:
                declared = int(length)
            except ValueError as exc:
                raise BootstrapError("Invalid Content-Length") from exc
            if declared < 0 or declared > limit:
                raise BootstrapError("Download exceeds its size limit")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise BootstrapError("Download exceeds its size limit")
    return data


def inspect_destination(target: Path) -> None:
    # Check lexical ancestors before resolving anything, so symlinks are not
    # silently followed. Every payload path is later inside a new 0700 root.
    for ancestor in (target, *target.parents):
        try:
            info = ancestor.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise BootstrapError("Destination contains a symlink")
        if ancestor == target:
            raise BootstrapError("Destination must not exist, even if it is empty")
        if not stat.S_ISDIR(info.st_mode):
            raise BootstrapError("Destination ancestor is not a directory")


def make_destination(target: Path) -> None:
    inspect_destination(target)
    missing = []
    parent = target.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700)
    # A competing creation fails here; an existing directory is never reused.
    target.mkdir(mode=0o700)
    target.chmod(0o700)


def write_new_file(target: Path, relative_path: str, data: bytes, mode: int) -> None:
    path = target.joinpath(*PurePosixPath(relative_path).parts)
    parent = target
    for part in PurePosixPath(relative_path).parts[:-1]:
        parent = parent / part
        try:
            parent.mkdir(mode=0o700)
        except FileExistsError:
            info = parent.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise BootstrapError("Unsafe payload directory")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, mode)
    with os.fdopen(descriptor, "wb") as stream:
        os.fchmod(stream.fileno(), mode)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def prepare_payload(target: Path) -> None:
    if not HEX40.fullmatch(PAYLOAD_COMMIT) or not HEX64.fullmatch(MANIFEST_SHA256):
        raise BootstrapError("این نسخه هنوز با commit و SHA-256 نهایی تثبیت نشده است")
    inspect_destination(target)
    opener = urllib.request.build_opener(
        # Public, hash-pinned downloads may use the machine's configured proxy.
        # The payload's local Ollama client separately disables all proxies.
        urllib.request.ProxyHandler(),
        NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    print("در حال دریافت و بررسی بستهٔ ثابت پایلوت…", file=sys.stderr, flush=True)
    raw_manifest = fetch(opener, MANIFEST_NAME, MAX_MANIFEST_BYTES)
    if hashlib.sha256(raw_manifest).hexdigest() != MANIFEST_SHA256:
        raise BootstrapError("Manifest SHA-256 mismatch")
    try:
        manifest = json.loads(raw_manifest.decode("utf-8"), object_pairs_hook=no_duplicate_keys,
                              parse_constant=invalid_json_constant)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise BootstrapError("Invalid UTF-8 JSON manifest") from exc
    if (not isinstance(manifest, dict) or manifest.get("schema") != EXPECTED_SCHEMA
            or manifest.get("entrypoint") != ENTRYPOINT):
        raise BootstrapError("Unsupported manifest schema or entrypoint")
    files = manifest.get("files")
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES or ENTRYPOINT not in files:
        raise BootstrapError("Invalid manifest file list")
    declared_total = len(raw_manifest)
    entries = []
    for name, metadata in files.items():
        name = checked_path(name)
        if not isinstance(metadata, dict):
            raise BootstrapError("Invalid manifest file metadata")
        size = metadata.get("bytes")
        digest = metadata.get("sha256")
        if (isinstance(size, bool) or not isinstance(size, int) or not 0 < size < MAX_FILE_BYTES
                or not isinstance(digest, str) or not HEX64.fullmatch(digest)):
            raise BootstrapError("Invalid payload size or SHA-256")
        declared_total += size
        if declared_total >= MAX_TOTAL_BYTES:
            raise BootstrapError("Payload exceeds total size limit")
        entries.append((name, size, digest))
    declared_names = {name for name, _, _ in entries}
    for name in declared_names:
        if any(str(parent) in declared_names for parent in PurePosixPath(name).parents):
            raise BootstrapError("A payload file is also used as a directory")
    # Verify everything before writing even the first payload file.
    payload = {}
    for name, size, digest in sorted(entries):
        data = fetch(opener, name, size)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise BootstrapError(f"Payload integrity check failed: {name}")
        payload[name] = data
    make_destination(target)
    print(f"RUN_DIR={target}", flush=True)
    for name, data in payload.items():
        write_new_file(target, name, data, 0o700 if PurePosixPath(name).suffix == ".sh" else 0o600)
    write_new_file(target, MANIFEST_NAME, raw_manifest, 0o600)
    print(f"PAYLOAD_VERIFIED={PAYLOAD_COMMIT}", flush=True)


def print_result_status(target: Path) -> None:
    reports = sorted((target / "results").glob("*/report.json"), key=lambda p: p.stat().st_mtime)
    if not reports:
        print("CORE_STATUS=UNKNOWN\nQWEN_STATUS=NOT_REPORTED", flush=True)
        return
    try:
        report = json.loads(reports[-1].read_text(encoding="utf-8"))
        value = report.get("core_passed")
        core = "PASS" if value is True else "FAIL" if value is False else "UNKNOWN"
        model = report.get("live_model_status", "NOT_REPORTED")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", model):
            model = "INVALID_STATUS"
        print(f"REPORT={reports[-1]}\nCORE_STATUS={core}\nQWEN_STATUS={model}", flush=True)
        probe = report.get("ollama_probe", {})
        diagnostic = {
            "ollama_status": probe.get("status"),
            "requested_model": probe.get("requested_model"),
            "first_error": probe.get("error"),
            "failed_checks": [],
        }
        for trial in report.get("trials", []):
            live = trial.get("live_model", {})
            if not diagnostic["first_error"] and live.get("error"):
                diagnostic["first_error"] = live["error"]
            diagnostic["failed_checks"].extend(
                key for key, passed in live.get("checks", {}).items() if passed is False
            )
        if diagnostic["first_error"]:
            diagnostic["first_error"] = str(diagnostic["first_error"])[:300]
        diagnostic["failed_checks"] = sorted(set(diagnostic["failed_checks"]))
        print("MODEL_DIAGNOSTIC=" + json.dumps(diagnostic, ensure_ascii=False), flush=True)
    except (OSError, ValueError, TypeError, AttributeError):
        print("CORE_STATUS=UNKNOWN\nQWEN_STATUS=INVALID_REPORT", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", help="A fresh, nonexistent directory")
    parser.add_argument("--download-only", action="store_true", help="Verify and save, without executing the pilot")
    args = parser.parse_args(argv)
    if args.destination:
        target = Path(os.path.abspath(os.path.expanduser(args.destination)))
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = Path.home() / "nasuraya-experiments" / f"emotion-pilot-{stamp}-{secrets.token_hex(4)}"
    try:
        prepare_payload(target)
        if args.download_only:
            print("CORE_STATUS=NOT_RUN\nQWEN_STATUS=NOT_RUN", flush=True)
            return 0
        # Ignore shell startup files; they are outside this reviewed payload.
        environment = dict(os.environ)
        environment.pop("BASH_ENV", None)
        environment.pop("ENV", None)
        result = subprocess.run(["/usr/bin/bash", str(target / ENTRYPOINT)], cwd=target,
                                env=environment, check=False)
        print_result_status(target)
        return result.returncode if result.returncode >= 0 else 128 - result.returncode
    except (BootstrapError, OSError, urllib.error.URLError, subprocess.SubprocessError) as exc:
        print(f"BOOTSTRAP_ERROR={type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
