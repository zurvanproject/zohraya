"""Read a closed, synthetic seven-flag corpus using the real Atmosphere classifier."""
from tools.atmosphere_defensive_ritual_sim import decide

from .contract import Envelope, VERSION

# Git blob of the pure decide() implementation; checked by the regression suite.
CLASSIFIER_REV = "11ba6ad8a6d8a4b3a75f215544ff2d13f14c334c"
# Bit order, sample times and event identity are part of this fixture revision.
CORPUS = "unity:atmosphere:seven-flags/1"
FLAGS = ("source_bound", "signature_checked", "fresh", "scope_bound",
         "unique_nonce", "conflict_free", "unknowns_reviewed")


def observe_case(index):
    """Index is a fixture coordinate, never a live packet, time or permission."""
    if type(index) is not int or not 0 <= index < 128:
        raise ValueError("expected fixture index 0..127")
    signal = {name: bool(index & (1 << bit)) for bit, name in enumerate(FLAGS)}
    verdict = decide("seven_stars", signal)
    if verdict not in ("CANDIDATE_NOT_ATTESTED", "HOLD"):
        raise ValueError("unsupported synthetic verdict")
    return Envelope(
        version=VERSION, module="Atmosphere", instance=CORPUS, stream="seven_stars",
        event_id=f"{CLASSIFIER_REV}:{index}", sequence=index,
        clock=f"{CORPUS}:synthetic-seconds", sampled_s=float(index),
        source_revision=CLASSIFIER_REV, mode="offline_fixture",
        topic="fixture.verdict==CANDIDATE_NOT_ATTESTED",
        binary_value=int(verdict == "CANDIDATE_NOT_ATTESTED"),
        evidence_root=CORPUS, uncertainty=None,
        falsifier="Compare the indexed fixture flags and pinned seven_stars verdict.",
    )
