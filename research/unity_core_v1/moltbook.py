"""Optional, offline Moltbook fixture projection. No transport or persistent state."""
import hashlib
import json

from .contract import Envelope, VERSION

REV = "ddbe3974c7a432f04534d284817e83eee649ed2129335b91195c601ff8d0f66d"
ROOT = "unity:moltbook:synthetic-snapshot/1"


def observe_fixture(snapshot, row, *, enabled=False, stop=True, invalidation_ref=None):
    """Report *presence* of one public fixture row, never its text or truth."""
    if enabled is not True or stop is not False:
        return ()
    if type(snapshot) is not bytes or len(snapshot) > 4096:
        raise ValueError("bounded fixture bytes required")
    if hashlib.sha256(snapshot).hexdigest() != REV:
        raise ValueError("unknown synthetic snapshot")
    rows = json.loads(snapshot)["rows"]
    if type(row) is not int or not 0 <= row < len(rows):
        raise ValueError("invalid fixture row")
    entry = rows[row]
    if entry["visibility"] != "public":
        return ()
    return (Envelope(
        VERSION, "Atmosphere", ROOT, "moltbook:fixture:public-presence",
        f"{REV}:{row}", row, ROOT + ":synthetic-s", entry["sampled_s"],
        REV, "public_untrusted_fixture", "fixture.public_row_present", 1,
        ROOT, None, "Pinned fixture has no public row at this ordinal.",
        invalidation_ref),)
