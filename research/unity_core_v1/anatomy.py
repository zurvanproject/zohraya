"""Read two design records. Neither record identifies a running body."""
from hashlib import sha256
import json

from .contract import Envelope, VERSION

PHENOTYPE = "2dc8906c57de807f7adfeebdae21d2f3049accc75b4a65f5effafd127e6e3d37"
ANATOMY = "f0a8f47de3b23d15f257b56767308b82cb4f41cd765232599e9343631397b64b"
CORPUS = "unity:identity-anatomy:design-queries/1"
# Published v1 fixture coordinates. Do not reorder or reuse a slot.
_COUNTS = ("fingers_per_hand", "toes_per_foot", "horns")
_FLAGS = ("digitigrade", "sacral_tail", "high_energy_core_in_head",
          "external_converter_default_active")


def observe_design(phenotype_bytes, anatomy_bytes, field, expected, *, invalidation_ref=None):
    """Two typed answers to one design query, or no observations on source drift."""
    if type(field) is not str:
        raise ValueError("unknown design field")
    if field in _COUNTS and type(expected) is int and 0 <= expected <= 6:
        slot = 7 * _COUNTS.index(field) + expected
    elif field in _FLAGS and type(expected) is bool:
        slot = 7 * len(_COUNTS) + 2 * _FLAGS.index(field) + int(expected)
    else:
        raise ValueError("unsupported design query")

    sources = (("phenotype", PHENOTYPE, phenotype_bytes),
               ("anatomy", ANATOMY, anatomy_bytes))
    for _, digest, raw in sources:
        if type(raw) is not bytes or sha256(raw).hexdigest() != digest:
            raise ValueError("design source revision mismatch")

    topic = f"design.{field}=={json.dumps(expected)}"
    records = []
    for stream, digest, raw in sources:
        doc = json.loads(raw)
        if stream == "anatomy":
            doc = doc["baseline_contract"]
        value = doc["phenotype_contract"][field]
        records.append(Envelope(
            VERSION, "Identity/Anatomy", CORPUS, stream, f"{digest}:{slot}",
            slot, CORPUS + ":synthetic-seconds", float(slot), digest,
            "offline_fixture", topic, int(type(value) is type(expected) and value == expected),
            CORPUS + ":shared-design", None,
            "A different typed value in this pinned record refutes a positive match.",
            invalidation_ref))
    return tuple(records)
