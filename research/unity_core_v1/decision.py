"""Offline observation of the native two-option ranker on a fixed fixture grid."""
from runtimes.tadash_body.decision_core import Action, Consequence, DecisionCore

from .contract import Envelope, VERSION

RANKER_REV = "abe1cd3c0d32e3591432345b92ab48fc49c4275b"
CORPUS = "unity:decision:two-options/1"


def _option(name, profile):
    # Three independent fixture coordinates, not independent evidence sources.
    return Action(name, (Consequence(probability=1, harm=.75 if profile & 4 else 0,
                                     confidence=.5 if profile & 2 else 1,
                                     benefit=1 if profile & 1 else 0),),
                  respect=.5, honesty=.5, balance=.5, dignity=.5,
                  compassion=.5, disharmony=0)


def observe_pair(a, b, *, stop, invalidation_ref=None):
    """a and b are fixture profiles 0..7. Only an explicit False permits ranking."""
    if stop is not False:
        return ()
    if any(type(x) is not int or not 0 <= x < 8 for x in (a, b)):
        raise ValueError("expected two fixture profiles in 0..7")

    decision = DecisionCore().decide((_option("A", a), _option("B", b)))
    slot = 8 * a + b
    rows = []
    for e in decision.options:
        rows.extend(((e.action_id + ".eligible", e.eligible, e.uncertainty),
                     (e.action_id + ".selected", e.action_id == decision.selected_action,
                      e.uncertainty)))
    rows.append(("abstained", decision.selected_action is None, decision.uncertainty))
    # U is the ranker's heuristic for the option (or decision), not a probability.
    return tuple(Envelope(
        version=VERSION, module="Decision Core", instance=CORPUS, stream=stream,
        event_id=f"{RANKER_REV}:{slot}", sequence=slot,
        clock=CORPUS + ":synthetic-seconds", sampled_s=float(slot),
        source_revision=RANKER_REV, mode="offline_fixture", topic="ranker." + stream,
        binary_value=int(value), evidence_root=CORPUS, uncertainty=u,
        falsifier="Native default ranker on the same ordered profiles yields another value or U.",
        invalidation_ref=invalidation_ref,
    ) for stream, value, u in rows)
