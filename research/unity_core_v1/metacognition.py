"""Descriptive calibration of two synthetic parity forecasts, without inference."""
from tools.nasu_self_knowledge_lab import calibration_preview

from .contract import Envelope, VERSION

SCORER_REV = "6d5d1a4385e8a0c66352ba66b24de012de630a3c"
CORPUS = "unity:metacognition:parity-pair/1"


def observe_forecasts(predictions, q2, q3, *, stop, invalidation_ref=None):
    """Bits 0 and 1 predict 'even' for 2 and 3. q2/q3 are confidence in quarters."""
    if stop is not False:
        return ()
    if any(type(v) is not int or not 0 <= v <= maximum
           for v, maximum in ((predictions, 3), (q2, 4), (q3, 4))):
        raise ValueError("invalid parity fixture coordinates")
    cases = []
    for i, (number, q) in enumerate(((2, q2), (3, q3))):
        predicted_even = bool(predictions & (1 << i))
        cases.append({"id": f"parity:{number}", "confidence": q / 4,
                      "correct": predicted_even == (number % 2 == 0),
                      "grader": "independent_fixed_rubric"})
    scores = calibration_preview(cases)
    slot = (predictions * 5 + q2) * 5 + q3
    # Scores describe this pair only. No confidence interval or live capability.
    return tuple(Envelope(
        version=VERSION, module="Metacognition", instance=CORPUS, stream=name,
        event_id=f"{SCORER_REV}:{slot}", sequence=slot, sampled_s=float(slot),
        clock=CORPUS + ":synthetic-seconds", source_revision=SCORER_REV,
        mode="offline_fixture", topic="pair." + name, binary_value=int(value),
        evidence_root=CORPUS, uncertainty=None, invalidation_ref=invalidation_ref,
        falsifier="The pinned scorer on the same two graded forecasts contradicts this predicate.",
    ) for name, value in (("both_correct", scores["accuracy"] == 1),
                          ("zero_bin_gap", scores["ece_5bin"] == 0),
                          ("zero_brier", scores["brier"] == 0)))
