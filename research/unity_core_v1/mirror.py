"""Read the published Mirror recording; never replay a body or interpolate a frame."""
from datetime import datetime
from hashlib import sha256
import json

from .contract import Envelope, VERSION

RECORDING_SHA256 = "5f0dacfc1070ad4729ae942663b91132e92297b648ad978d1de681cb99eab214"


def recorded_walk_pairs(recording: bytes):
    """Project requested/actual 'walk' separately in stable source order.

    No external identifiers, display clocks or confidence values are inferred.
    The digest identifies an export, not an independently verified checkpoint.
    """
    if type(recording) is not bytes or sha256(recording).hexdigest() != RECORDING_SHA256:
        raise ValueError("expected the pinned Mirror export")
    data = json.loads(recording)
    result = []
    for scenario, run in data["scenarios"].items():
        root = f"mirror-recording:{RECORDING_SHA256}:{scenario}"
        for frame in run["frames"]:
            sample = datetime.fromisoformat(frame["simulated_wall_utc"]).timestamp()
            pair = tuple(Envelope(
                VERSION, "Mirror", "recorded-synthetic-body", root,
                f"{frame['revision']}:{frame['checkpoint_sha256']}:{field}",
                frame["revision"], "mirror:simulated-utc:unix-s", sample,
                RECORDING_SHA256, "offline_fixture", f"recorded.{field}==walk",
                int(frame[field] == "walk"), root, None,
                f"compare {field} in the pinned {scenario} frame at this revision"
            ) for field in ("requested", "actual"))
            result.append(pair)
    return tuple(result)
