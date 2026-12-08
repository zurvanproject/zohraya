"""Synthetic-only adapter for the pinned, unmodified Emotion Engine.

This module stores no production state. The host owns evidence validation,
factual retrieval and model calls. One record() call is one short session.
Time advance is explicitly simulated; no system clock is changed. The host
policy preserves trust during absence. Upstream's original absence-trust
decay is evaluated on a separate synthetic copy and reported for comparison.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


UPSTREAM_COMMIT = "e7fab5c3984a4885ac74c972d573b05b45a8c496"
UPSTREAM_HELPER_SHA256 = "febb841088fe6946b763aecd8d9fa73c6648c6804f611e6f6852595450c85088"
HELPER_PATH = Path(__file__).resolve().parent / "vendor/emotion-engine/scripts/emotion_engine_utils.py"
if hashlib.sha256(HELPER_PATH.read_bytes()).hexdigest() != UPSTREAM_HELPER_SHA256:
    raise RuntimeError("Pinned Emotion Engine helper checksum mismatch")
_spec = importlib.util.spec_from_file_location("nasuraya_pilot_emotion_engine", HELPER_PATH)
engine = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(engine)

META_KEY = "nasuraya_synthetic_pilot"
ADAPTER_VERSION = "0.1.0"
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"{label} must be a nonempty ASCII identifier of at most 128 characters")
    return value


def _finite(value: Any, label: str, lower: float, upper: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    value = float(value)
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"{label} must be finite and between {lower} and {upper}")
    return value


def _read(path: Path) -> dict:
    engine.require_managed_state_file(path)
    state = engine.load_state_from_path(path, validate_raw_shape=True)
    engine.require_managed_runtime_writable(path, state)
    meta = state.get(META_KEY)
    if not isinstance(meta, dict) or meta.get("synthetic") is not True:
        raise ValueError("Adapter only accepts its own explicitly synthetic state files")
    if meta.get("upstream_commit") != UPSTREAM_COMMIT:
        raise ValueError("State upstream provenance mismatch")
    return state


def _logical_now(state: dict) -> datetime:
    meta = state[META_KEY]
    if meta["clock_mode"] == "simulated":
        return engine.parse_iso_datetime(meta["simulated_time_iso"])
    return _now()


def _snapshot(state: dict, path: Path) -> dict:
    return {
        "status": "ok",
        "synthetic": True,
        "identity": deepcopy(state["identity"]),
        "emotion": deepcopy(state["emotion"]),
        "pad": engine.emotion_to_pad(state["emotion"]),
        "trust": state["trust"],
        "total_turns": state["total_turns"],
        "session_count": state["session_count"],
        "session": deepcopy(state["session"]),
        "emotion_log": deepcopy(state["emotion_log"]),
        "evidence": deepcopy(state[META_KEY]["evidence_receipts"]),
        "public_status": engine.public_status(state),
        "clock": {key: deepcopy(state[META_KEY][key]) for key in (
            "clock_mode", "simulated_time_iso", "mood_cursor_iso"
        )},
        "provenance": {
            "upstream_commit": UPSTREAM_COMMIT,
            "upstream_helper_sha256": UPSTREAM_HELPER_SHA256,
            "adapter_version": ADAPTER_VERSION,
            "absence_trust_policy": "preserve_trust_without_explicit_evidence",
            "raw_upstream_absence_decay_is_overridden_by_host": True,
        },
        "native_state": {key: deepcopy(value) for key, value in state.items() if key != META_KEY},
        "state": deepcopy(state),
        "state_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def snapshot(path: str | Path) -> dict:
    """Read exact persisted state; does not apply decay, recover or rewrite it."""
    path = Path(path)
    with engine.state_file_lock(path):
        return _snapshot(_read(path), path)


def initialize(path: str | Path, character_id: str, relationship_id: str) -> dict:
    """Create a fresh identity-bound synthetic state; never overwrite another state."""
    character_id = _identifier(character_id, "character_id")
    relationship_id = _identifier(relationship_id, "relationship_id")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with engine.state_file_lock(path):
        if path.exists():
            state = _read(path)
            engine.assert_state_identity(state, character_id, relationship_id)
            return {"status": "already_initialized", "snapshot": _snapshot(state, path)}
        state = engine.default_state(character_id, relationship_id)
        now = _iso(_now())
        state["last_interaction_iso"] = now
        state[META_KEY] = {
            "synthetic": True,
            "adapter_version": ADAPTER_VERSION,
            "upstream_commit": UPSTREAM_COMMIT,
            "created_at_wall_iso": now,
            "clock_mode": "wall",
            "simulated_time_iso": None,
            "mood_cursor_iso": now,
            "absence_trust_policy": "preserve_trust_without_explicit_evidence",
            "evidence_receipts": [],
            "decay_history": [],
        }
        engine.save_state(path, state)
        return {"status": "initialized", "snapshot": _snapshot(state, path)}


def _validated_event(event: dict) -> dict:
    if not isinstance(event, dict):
        raise ValueError("event must be an object")
    result = deepcopy(event)
    for key in ("character_id", "relationship_id", "session_id", "event_id"):
        result[key] = _identifier(event.get(key), key)
    if event.get("host_approved") is not True:
        raise PermissionError("host_approval_required")
    if event.get("subject") not in engine.POLICY_SUBJECTS:
        raise ValueError("unsupported subject")
    if event.get("event_type") not in engine.POLICY_EVENT_TYPES:
        raise ValueError("unsupported event_type")
    message = event.get("message")
    if not isinstance(message, str) or not message or len(message) > 4000:
        raise ValueError("message must contain 1 to 4000 characters")
    evidence = event.get("evidence")
    if not isinstance(evidence, dict):
        raise LookupError("missing_evidence")
    source_id = _identifier(evidence.get("source_id"), "source_id")
    quote = evidence.get("quote")
    if (evidence.get("synthetic") is not True or evidence.get("speaker") != "user"
            or not isinstance(quote, str) or not 1 <= len(quote) <= 240 or quote not in message):
        raise LookupError("evidence_quote_or_provenance_rejected")
    result["evidence"] = {"source_id": source_id, "quote": quote, "speaker": "user", "synthetic": True}
    pad = event.get("pad")
    if not isinstance(pad, dict) or set(pad) != {"P", "A", "D"}:
        raise ArithmeticError("pad must contain exactly P, A and D")
    try:
        result["pad"] = {
            key: _finite(pad[key], key, *engine.PAD_LIMITS[engine.PAD_LONG[key]])
            for key in ("P", "A", "D")
        }
        result["salience"] = _finite(event.get("salience", 0.7), "salience", 0.0, 1.0)
    except ValueError as exc:
        raise ArithmeticError(str(exc)) from exc
    trust_evidence = event.get("trust_evidence", [])
    if isinstance(trust_evidence, dict):
        trust_evidence = [trust_evidence]
    if not isinstance(trust_evidence, list) or len(trust_evidence) > 4:
        raise LookupError("invalid_trust_evidence")
    checked = []
    for item in trust_evidence:
        if not isinstance(item, dict) or item.get("evidence_type") not in engine.TRUST_EVIDENCE_RULES:
            raise LookupError("invalid_trust_evidence_type")
        if item.get("source") != source_id or item.get("eligible") is not True:
            raise LookupError("trust_evidence_not_bound_to_source")
        rule = engine.TRUST_EVIDENCE_RULES[item["evidence_type"]]
        checked.append({
            "evidence_id": _identifier(item.get("evidence_id"), "trust_evidence_id"),
            "evidence_type": item["evidence_type"],
            "source": source_id,
            "eligible": True,
            "weight": _finite(item.get("weight", rule["default_weight"]), "trust_weight", 0.0, rule["max_weight"]),
        })
    result["trust_evidence"] = checked
    return result


def _mood_decay(state: dict, logical_time: datetime) -> dict:
    """Use original mood decay on a marked synthetic copy, retaining actual trust.

    The copied timestamp represents only the tested elapsed interval. Real
    time and the persisted native interaction timestamps are not backdated.
    """
    meta = state[META_KEY]
    cursor = engine.parse_iso_datetime(meta["mood_cursor_iso"])
    seconds = max(0.0, (logical_time - cursor).total_seconds())
    trust_before = float(state["trust"])
    reference = deepcopy(state)
    reference["last_interaction_iso"] = _iso(_now() - timedelta(seconds=seconds))
    raw_mood = engine.compute_mood_time_decay(deepcopy(reference))
    raw_trust = engine.compute_trust_time_decay(deepcopy(reference))
    state["emotion"] = deepcopy(raw_mood["emotion"])
    state["affective_pulse"] = deepcopy(raw_mood["affective_pulse"])
    meta["mood_cursor_iso"] = _iso(logical_time)
    return {
        "elapsed_seconds": seconds,
        "raw_absence_trust_delta": round(float(raw_trust["trust"]) - trust_before, 4),
        "adapted_absence_trust_delta": round(float(state["trust"]) - trust_before, 4),
        "raw_reference": "unmodified compute_trust_time_decay on a separate synthetic interval fixture",
        "system_clock_changed": False,
        "native_interaction_timestamps_backdated": False,
    }


def record(path: str | Path, event: dict) -> dict:
    """Validate evidence, run one upstream session and atomically persist it.

    Success: status=recorded/state_only plus snapshot and lifecycle results.
    Rejections return a status and mutated=False without writing state.
    Every event needs a unique session_id and event_id. Identities and approval
    are supplied by the host, never accepted directly from an LLM response.
    """
    raw_event_id = event.get("event_id") if isinstance(event, dict) else None
    try:
        event = _validated_event(event)
    except PermissionError as exc:
        return {"status": "host_veto", "reason": str(exc), "event_id": raw_event_id, "mutated": False}
    except LookupError as exc:
        return {"status": "evidence_rejected", "reason": str(exc), "event_id": raw_event_id, "mutated": False}
    except ArithmeticError as exc:
        return {"status": "invalid_pad", "reason": str(exc), "event_id": raw_event_id, "mutated": False}
    except (ValueError, TypeError) as exc:
        return {"status": "invalid_event", "reason": str(exc), "event_id": raw_event_id, "mutated": False}

    path = Path(path)
    with engine.state_file_lock(path):
        state = _read(path)
        ids = {key: event[key] for key in ("character_id", "relationship_id")}
        try:
            engine.require_expected_state_identity(state, **ids)
        except ValueError as exc:
            return {"status": "identity_mismatch", "reason": str(exc), "event_id": raw_event_id, "mutated": False}
        if engine.event_already_processed(state, raw_event_id):
            return {"status": "duplicate_event", "event_id": raw_event_id, "mutated": False}
        if engine.session_record(state, event["session_id"]):
            return {"status": "session_reused", "event_id": raw_event_id, "mutated": False}
        policy = engine.record_policy(
            state, event["message"], subject=event["subject"], event_type=event["event_type"],
            host_approved=True, memory_owner="jiuwen", source="host_validated_synthetic_fixture",
        )
        if policy["decision"] in {"respond_only", "route_host_memory"}:
            return {"status": "not_recorded", "event_id": raw_event_id, "mutated": False, "decision": policy["decision"], "policy": policy}
        logical_time = _logical_now(state)
        decay = _mood_decay(state, logical_time)
        # Native session_start normally applies absence trust decay. The host
        # has already handled the elapsed interval; the new interaction begins
        # now, so session_start sees zero elapsed time and keeps its guards.
        state["last_interaction_iso"] = _iso(_now())
        sid = event["session_id"]
        state, started = engine.session_start(state, sid, "pilot:start:" + raw_event_id, **ids)
        if started["status"] != "started":
            return {**started, "event_id": raw_event_id, "mutated": False}
        upstream_event = {
            **ids, "session_id": sid, "event_id": raw_event_id,
            "message": event["message"], "subject": event["subject"],
            "event_type": event["event_type"], "host_approved": True,
            "memory_owner": "jiuwen", "source": "host_validated_synthetic_fixture",
            "trust_evidence": event["trust_evidence"],
        }
        memory = {
            "appraisal": event["event_type"],
            "situation": event["evidence"]["quote"],
            "relational_meaning": "Synthetic host classification: " + event["event_type"],
            "salience": event["salience"],
        }
        pad = event["pad"]
        state, recorded = engine.evaluate_and_record_turn(
            state, upstream_event, p=pad["P"], a=pad["A"], d=pad["D"], memory=memory, **ids
        )
        if recorded["status"] not in {"recorded", "state_only"}:
            return {**recorded, "event_id": raw_event_id, "mutated": False}
        state, closed = engine.session_end(state, sid, "pilot:end:" + raw_event_id, **ids)
        if closed["status"] != "closed":
            return {**closed, "event_id": raw_event_id, "mutated": False}
        state, settlement = engine.settle_trust(state, sid, "pilot:settle:" + raw_event_id, **ids)
        if settlement["status"] not in {"settled", "no_eligible_evidence"}:
            return {**settlement, "event_id": raw_event_id, "mutated": False}
        receipts = state[META_KEY]["evidence_receipts"]
        receipts.append({
            **deepcopy(event["evidence"]), "event_id": raw_event_id, "session_id": sid,
            "event_type": event["event_type"], "subject": event["subject"],
            "pad_source": event.get("pad_source", "host_supplied_synthetic"),
            "logical_time_iso": _iso(logical_time), "observed_wall_time_iso": _iso(_now()),
        })
        state[META_KEY]["evidence_receipts"] = receipts[-256:]
        engine.save_state(path, state)
        return {
            "status": recorded["status"], "event_id": raw_event_id, "mutated": True,
            "decision": recorded["decision"], "started": started, "recorded": recorded,
            "closed": closed, "settlement": settlement, "decay": decay,
            "snapshot": _snapshot(state, path),
        }


def advance_time(path: str | Path, seconds: float) -> dict:
    """Advance only the synthetic logical clock and apply mood-only decay.

    Returned raw_absence_trust_delta is measured independently with original
    upstream code on a copied fixture, not applied to the adapter's state.
    """
    seconds = _finite(seconds, "seconds", 0.0, 10 * 365 * 86400.0)
    path = Path(path)
    with engine.state_file_lock(path):
        state = _read(path)
        if not state.get("enabled", True):
            return {"status": "paused", "mutated": False}
        meta = state[META_KEY]
        before = engine.parse_iso_datetime(meta["mood_cursor_iso"])
        after = before + timedelta(seconds=seconds)
        meta["clock_mode"] = "simulated"
        meta["simulated_time_iso"] = _iso(after)
        decay = _mood_decay(state, after)
        entry = {
            **decay, "clock_mode": "simulated", "logical_before_iso": _iso(before),
            "logical_after_iso": _iso(after), "observed_wall_time_iso": _iso(_now()),
        }
        meta["decay_history"] = (meta["decay_history"] + [entry])[-32:]
        engine.save_state(path, state)
        return {"status": "advanced", "mutated": True, **entry, "snapshot": _snapshot(state, path)}
