"""Offline, synthetic-only JiuwenMemory 0.2.2 pilot adapter.

Persistence is HOST SQLite followed by rehydration into a fresh Jiuwen runtime
on EVERY recall. This is not a native persistent Jiuwen search index. The real
Jiuwen add/search APIs construct and query the process-local indices. No model,
remote database, or network embedding provider is configured.

Jiuwen 0.2.2's default tokenizer drops Persian words. A small Unicode tokenizer
is registered through its public TokenizerProducer extension point; upstream
files are not changed. Retrieval remains lexical / hashing-vector retrieval,
not a validated Persian semantic model.

The path argument is a dedicated SQLite FILE, not a directory. Development
authentication is used only inside this isolated synthetic harness. This module
is not an authentication boundary and must not be exposed as a network service.
Only items whose original speaker is 'user' are returned in `items`; `raw_items`
retains all Jiuwen hits in the requested user's scope for provenance inspection.
An `evidence_id` is the record's `source_id`; event_id is preserved separately.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
from typing import Any, Iterator


MODE = "host_sqlite_source_plus_jiuwen_rehydration"
SCHEMA_VERSION = "1"
EXPECTED_VERSION = "0.2.2"
TOKENIZER_NAME = "nasuraya_pilot_unicode_v1"
ORG = "synthetic-emotion-pilot"
FIELDS = ("text", "source_id", "event_id", "user_id", "session_id", "speaker")
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_tokenizer_registered = False


def unicode_tokens(text: str) -> list[str]:
    """Basic Unicode word splitting, with common Persian/Arabic normalization.

    This performs no stemming or semantic inference. Half spaces separate
    lexical tokens. Diacritics are omitted so equivalent written forms match.
    """
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = normalized.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    normalized = "".join(c for c in normalized if not unicodedata.category(c).startswith("M"))
    return _TOKEN_RE.findall(normalized)


def _register_tokenizer() -> None:
    global _tokenizer_registered
    if _tokenizer_registered:
        return
    from jiuwen_memory.common.base import PluginType
    from jiuwen_memory.common.tokenizer.base import Tokenizer, TokenizerProducer

    class PilotUnicodeTokenizer(Tokenizer):
        def plugin_type(self):
            return PluginType.TOKENIZER

        def health(self) -> None:
            return None

        def tokenize(self, text: str) -> list[str]:
            return unicode_tokens(text)

    @TokenizerProducer.register(TOKENIZER_NAME)
    def build_pilot_unicode_tokenizer(config):
        return PilotUnicodeTokenizer()

    _tokenizer_registered = True


def _package_version() -> str:
    found = version("JiuwenMemory")
    if found != EXPECTED_VERSION:
        raise RuntimeError(f"This pilot requires JiuwenMemory=={EXPECTED_VERSION}; found {found}")
    return found


def _path(path: str | os.PathLike[str]) -> Path:
    result = Path(path).expanduser().resolve()
    if result.is_dir():
        raise ValueError("path must name a dedicated SQLite file, not a directory")
    return result


@contextmanager
def _connection(path: str | os.PathLike[str], *, create: bool = False) -> Iterator[sqlite3.Connection]:
    target = _path(path)
    if create:
        target.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(target), timeout=10)
    else:
        if not target.is_file():
            raise FileNotFoundError(f"Pilot memory does not exist: {target}")
        # mode=rw is deliberate: a typo must not silently create empty memory.
        db = sqlite3.connect(target.as_uri() + "?mode=rw", uri=True, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA secure_delete=ON")
        yield db
    finally:
        db.close()


def _check_schema(db: sqlite3.Connection) -> None:
    try:
        row = db.execute("SELECT value FROM pilot_meta WHERE key='schema_version'").fetchone()
    except sqlite3.DatabaseError as exc:
        raise ValueError("Refusing a SQLite file that is not this synthetic pilot's store") from exc
    if row is None or row[0] != SCHEMA_VERSION:
        raise ValueError("Unrecognized synthetic pilot memory schema")


def initialize(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Create a dedicated host source store, or validate an existing pilot store."""
    target = _path(path)
    existed = target.exists() and target.stat().st_size > 0
    with _connection(target, create=True) as db:
        if existed:
            _check_schema(db)
        else:
            with db:
                db.execute("CREATE TABLE pilot_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                db.execute("INSERT INTO pilot_meta VALUES('schema_version', ?)", (SCHEMA_VERSION,))
                db.execute("INSERT INTO pilot_meta VALUES('persistence_mode', ?)", (MODE,))
                db.execute("""CREATE TABLE pilot_records(
                    text TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    speaker TEXT NOT NULL,
                    text_sha256 TEXT NOT NULL,
                    created_utc TEXT NOT NULL,
                    PRIMARY KEY(user_id, event_id)
                )""")
    os.chmod(target, 0o600)
    return {"path": str(target), "mode": MODE, "schema_version": SCHEMA_VERSION,
            "native_index_persistence": False, "created": not existed}


def _validate_record(record: dict[str, Any]) -> dict[str, str]:
    if not isinstance(record, dict):
        raise TypeError("record must be a mapping")
    clean: dict[str, str] = {}
    for key in FIELDS:
        value = record.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"record.{key} must be a non-empty string")
        if "\x00" in value:
            raise ValueError(f"record.{key} must not contain NUL")
        if len(value) > (16000 if key == "text" else 256):
            raise ValueError(f"record.{key} exceeds pilot bounds")
        clean[key] = value
    if clean["speaker"] not in {"user", "assistant", "system", "tool"}:
        raise ValueError("speaker must be user, assistant, system, or tool")
    return clean


def remember(path: str | os.PathLike[str], record: dict[str, Any]) -> dict[str, Any]:
    """Persist original text and provenance in HOST SQLite; no extraction is run.

    Reusing a (user_id,event_id) with different content or provenance is rejected.
    Replaying the exact same event is idempotent.
    """
    clean = _validate_record(record)
    initialize(path)
    digest = hashlib.sha256(clean["text"].encode("utf-8")).hexdigest()
    with _connection(path) as db:
        _check_schema(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM pilot_records WHERE user_id=? AND event_id=?",
                (clean["user_id"], clean["event_id"]),
            ).fetchone()
            if existing is not None:
                if any(existing[key] != clean[key] for key in FIELDS):
                    raise ValueError("Conflicting replay for an existing user/event identifier")
                inserted = False
            else:
                db.execute(
                    "INSERT INTO pilot_records VALUES(?,?,?,?,?,?,?,?)",
                    tuple(clean[key] for key in FIELDS) + (
                        digest, datetime.now(timezone.utc).isoformat(),
                    ),
                )
                inserted = True
    return {"mode": MODE, "inserted": inserted, "event_id": clean["event_id"],
            "evidence_id": clean["source_id"], "user_id": clean["user_id"],
            "text_sha256": digest, "stored_by": "host_sqlite"}


def _records(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    with _connection(path) as db:
        _check_schema(db)
        # All synthetic users are indexed so the real Jiuwen scope boundary is
        # exercised. We do not merely prefilter SQLite to make isolation pass.
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM pilot_records ORDER BY created_utc, user_id, event_id"
        )]
    for row in rows:
        _validate_record(row)
        if hashlib.sha256(row["text"].encode("utf-8")).hexdigest() != row["text_sha256"]:
            raise ValueError("Stored text digest does not match the source record")
    return rows


def recall(path: str | os.PathLike[str], user_id: str, query: str, *, top_k: int = 10) -> dict[str, Any]:
    """Rehydrate and perform real Jiuwen retrieval, returning user evidence only.

    `raw_items` contains all matching speakers for the requested user; `items`
    contains only original user utterances. No result is synthesized on a miss.
    """
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id must be a non-empty string")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= 100:
        raise ValueError("top_k must be an integer from 1 to 100")
    found_version = _package_version()
    rows = _records(path)
    _register_tokenizer()
    from jiuwen_memory.api import Context, Scope, assemble_runtime, internal_context
    from jiuwen_memory.common.security.authentication.authentication_impl.dev_authenticator import (
        DevAuthenticator,
    )

    config = {"globals": {"log_level": "ERROR"},
              "tokenizer": {"default": {"target": TOKENIZER_NAME}}}
    runtime = assemble_runtime(config=config)
    indexed_units = 0
    source_by_key = {(row["user_id"], row["event_id"]): row for row in rows}
    try:
        for row in rows:
            scope = Scope(org=ORG, user=row["user_id"])
            security = internal_context(DevAuthenticator(actor=scope))
            metadata = {key: row[key] for key in FIELDS if key != "text"}
            metadata["text_sha256"] = row["text_sha256"]
            units = runtime.api.add(row["text"], scope, security=security, user_metadata=metadata)
            indexed_units += len(units)
        requested_scope = Scope(org=ORG, user=user_id)
        security = internal_context(DevAuthenticator(actor=requested_scope))
        result = runtime.api.search(
            query, Context(scope=requested_scope), security=security,
            top_k=top_k, with_trajectory=True,
        )
        raw_items: list[dict[str, Any]] = []
        for item in result.items:
            meta = item.user_metadata
            key = (meta.get("user_id"), meta.get("event_id"))
            original = source_by_key.get(key)
            if original is None:
                raise RuntimeError("Jiuwen result lacks an identifiable original source")
            if meta.get("user_id") != user_id:
                raise RuntimeError("Jiuwen returned a foreign user's record")
            if any(meta.get(field) != original[field] for field in FIELDS if field != "text"):
                raise RuntimeError("Jiuwen result provenance differs from the original source")
            raw_items.append({
                "evidence_id": meta["source_id"], "source_id": meta["source_id"],
                "event_id": meta["event_id"], "user_id": meta["user_id"],
                "session_id": meta["session_id"], "speaker": meta["speaker"],
                # This is Jiuwen's returned content, not a SQL text substitute.
                "text": item.content, "unit_id": item.unit_id, "score": item.score,
                "text_sha256": original["text_sha256"],
                "retrieved_text_matches_source": item.content == original["text"],
            })
        trajectory = [asdict(step) for step in result.trajectory]
        errors = [asdict(error) for error in result.errors]
    finally:
        runtime.close()
    return {
        "mode": MODE, "jiuwen_version": found_version,
        "native_index_persistence": False,
        "retrieval": "real_jiuwen_api_lexical_and_local_hashing_vectors",
        "tokenizer": TOKENIZER_NAME,
        "semantic_model": None, "network_backends": False,
        "query": query, "query_tokens": unicode_tokens(query),
        "user_id": user_id, "pid": os.getpid(),
        "rehydrated_source_records": len(rows), "indexed_units": indexed_units,
        "raw_items": raw_items,
        "items": [item for item in raw_items if item["speaker"] == "user"],
        "trajectory": trajectory, "errors": errors,
    }


def forget(path: str | os.PathLike[str], event_id: str, user_id: str) -> dict[str, Any]:
    """Delete the scoped HOST source row; a fresh recall cannot rehydrate it.

    No process-local index is retained by this adapter. This is logical source
    deletion, not a claim about forensic erasure of OS/filesystem snapshots.
    """
    if not all(isinstance(value, str) and value.strip() for value in (event_id, user_id)):
        raise ValueError("event_id and user_id must be non-empty strings")
    with _connection(path) as db:
        _check_schema(db)
        with db:
            cursor = db.execute(
                "DELETE FROM pilot_records WHERE user_id=? AND event_id=?", (user_id, event_id),
            )
            removed = cursor.rowcount
    return {"mode": MODE, "removed": removed, "event_id": event_id, "user_id": user_id,
            "deletion": "host_source_row; excluded_from_next_jiuwen_rehydration"}


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    init_parser = sub.add_parser("initialize")
    init_parser.add_argument("path")
    write_parser = sub.add_parser("remember", help="read one JSON record from stdin")
    write_parser.add_argument("path")
    read_parser = sub.add_parser("recall")
    read_parser.add_argument("path")
    read_parser.add_argument("user_id")
    read_parser.add_argument("query")
    read_parser.add_argument("--top-k", type=int, default=10)
    forget_parser = sub.add_parser("forget")
    forget_parser.add_argument("path")
    forget_parser.add_argument("event_id")
    forget_parser.add_argument("user_id")
    args = parser.parse_args()
    if args.operation == "initialize":
        output = initialize(args.path)
    elif args.operation == "remember":
        output = remember(args.path, json.load(sys.stdin))
    elif args.operation == "recall":
        output = recall(args.path, args.user_id, args.query, top_k=args.top_k)
    else:
        output = forget(args.path, args.event_id, args.user_id)
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    _main()
