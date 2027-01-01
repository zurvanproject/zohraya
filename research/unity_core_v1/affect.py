"""Two readouts of one synthetic case: supplied cue and engineered appraisal."""
from runtimes.tadash_body.retained_extensions import nasuraya_emotion_spectrum_v01 as spectrum

from .contract import Envelope, VERSION, invalidate

SPECTRUM_REV = "2b03e762e40659f68195627793db20e04f8465cc"
CORPUS = "unity:affect:hope-grid/1"


def observe_case(index, *, invalidation_ref=None):
    """Decode base-five digits (possibility, confidence, goal) in quarter units."""
    if type(index) is not int or not 0 <= index < 125:
        raise ValueError("expected fixture index 0..124")
    possibility, remainder = divmod(index, 25)
    confidence, goal = divmod(remainder, 5)
    signals = dict.fromkeys(spectrum.EXTRA_SIGNALS, 0.)
    signals.update(possibility=possibility / 4, value_goal=goal / 4)
    event = {"signals": signals, "confidence": confidence / 4}
    hope = spectrum.innovations({}, event, memory_enabled=False)["hope"]
    if type(hope) not in (int, float) or not 0 <= hope <= 1:
        raise ValueError("expected a finite normalized hope estimate on this grid")

    def readout(stream, topic, value, falsifier):
        e = Envelope(VERSION, "Affect", CORPUS, stream, f"{CORPUS}:{index}:{stream}",
                     index, CORPUS + ":synthetic-seconds", float(index), SPECTRUM_REV,
                     "offline_fixture", topic, int(value), CORPUS, None, falsifier)
        return e if invalidation_ref is None else invalidate(e, invalidation_ref)

    return (readout("input", "fixture.possibility>=0.5", possibility >= 2,
                    "Decode the high base-five digit: below two quarters falsifies a positive cue."),
            readout("appraisal", "model.hope_innovation>=0.25", hope >= .25,
                    "Recompute the pinned appraisal for this fixture and compare to one quarter."))
