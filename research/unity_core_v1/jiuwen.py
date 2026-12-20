"""Offline interpretation of a synthetic PR316 receipt; never connects to Jiuwen."""
import json

from .contract import Envelope, VERSION


CORPUS = "unity:jiuwen:aggregate-cases/1"
# The PR316 request-side schema pin, not a runtime identity or an attestation.
SCHEMA_SOURCE = "ccc390c680af425d5dec19bb8208dd4a68d9cbe7"


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate fixture field")
    return obj


def observe_fixture(raw, threshold, *, invalidation_ref=None):
    """Query a completed synthetic aggregate; no trial IDs or event times exist."""
    if type(raw) is not bytes or not 0 < len(raw) <= 4096:
        raise ValueError("bounded fixture bytes required")
    if type(threshold) is not int or not 1 <= threshold <= 3:
        raise ValueError("threshold must be an integer in 1..3")
    row = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if type(row) is not dict or set(row) != {
        "schema", "state", "version", "runs", "retrieval", "isolation"
    }:
        raise ValueError("completed fixture fields required")
    if (row["schema"], row["state"], row["version"]) != ("jiuwen-smoke/1", "completed", "0.2.2"):
        raise ValueError("unsupported fixture receipt")
    n, r, i = row["runs"], row["retrieval"], row["isolation"]
    if type(n) is not int or n != 3 or any(type(v) is not int or not 0 <= v <= n for v in (r, i)):
        raise ValueError("invalid aggregate counts")

    # Slots identify questions in the fixed corpus, not distinct retrieval events.
    slot = (4 * r + i) * 3 + threshold - 1
    answers = (("retrieved", r), ("isolated", i),
               ("joint_guaranteed", max(0, r + i - n)), ("joint_possible", min(r, i)))
    return tuple(Envelope(
        VERSION, "JiuwenMemory", CORPUS, name, str(slot), slot,
        CORPUS + ":synthetic-seconds", float(slot), SCHEMA_SOURCE, "offline_fixture",
        f"fixture.{name}>={threshold}", int(count >= threshold), CORPUS, None,
        "Enumerate all three-trial alignments consistent with both reported counts.",
        invalidation_ref,
    ) for name, count in answers)
