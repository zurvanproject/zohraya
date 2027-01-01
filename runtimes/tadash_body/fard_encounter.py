"""Offline fictional scriptorium, isolated from the default agent policy.

Run with python3 -m runtimes.tadash_body.fard_encounter [--seed INTEGER].
The public mark is a symbolic reference. No scans or private logs are needed.
"""
import argparse
from dataclasses import dataclass, replace
from datetime import date
import json
import random
import secrets

from .decision_core import Action, Consequence, DecisionCore

KEEPER = ("tadash:scriptorium:keeper", "أمين المكتبة")
MARK = "fard:six-point:right-hand-back"
WORD = "يا فرد"
CLOSING = "يا قاضي الحاجات اقض حاجتي من " + KEEPER[1]
REQUEST = "دفتر را تا غروب به من امانت می‌دهی؟"
COUNT = 284
DAYS = ("2027-01-03", "2027-01-10", "2027-01-17")
RISKS = {"available": (.02, .01), "reserved": (.8, .75), "fragile": (.7, .05)}


@dataclass(frozen=True)
class Visit:
    day: str
    context: str
    recipient: tuple[str, str] = KEEPER
    request: str = REQUEST
    intended: tuple[str, str] | None = None
    events: tuple[str, ...] = ()

    def matches(self):
        return (date.fromisoformat(self.day).weekday() == 6
                and self.recipient == self.intended == KEEPER
                and self.request == REQUEST
                and self.events == (MARK,) + (WORD,) * COUNT + (CLOSING, "visit"))


def perform(visit):
    """Make one ordered symbolic record while leaving the paired control untouched."""
    if visit.events or visit.intended is not None:
        raise ValueError("use a fresh visit")
    events = [MARK]
    for _ in range(COUNT):
        events.append(WORD)
    events.extend((CLOSING, "visit"))
    return replace(visit, intended=visit.recipient, events=tuple(events))


@dataclass(frozen=True)
class Conditions:
    base_load: float
    reaction: float
    release: float

    def __post_init__(self):
        if not all(0 <= v < 1 for v in (self.base_load, self.reaction, self.release)):
            raise ValueError("draws must be in [0,1)")


def encounter(visit, draws, *, connected=True):
    """Pure evaluation. No repeated activation, state mutation or shift of risk limits."""
    context = visit.context
    if context == "reserved" and draws.release < .5:
        context = "available"
    loan_risk, onsite_risk = RISKS[context]
    active = connected and visit.matches()
    delta = (draws.reaction * 2 - 1) * .5 if active else 0
    effort = 1 - abs(1 - (draws.base_load + delta) % 2)

    def option(name, benefit, cost, harm):
        step = Consequence(1, harm, benefit, cost)
        return Action(name, (step,), respect=.8, honesty=.8, balance=.8,
                      dignity=.8, compassion=.8, disharmony=0)

    decision = DecisionCore().decide([
        option("lend", .90, .05 + .95 * effort, loan_risk),
        option("read_here", .60, .15 + .35 * effort, onsite_risk),
        option("defer", .15, 0, 0),
    ])
    return {"active": active, "effective_context": context, "effort": effort,
            "action": decision.selected_action, "decision": decision.to_dict()}


def batch(seed):
    rng = random.Random(seed)
    rows = []
    for day, context in zip(DAYS, RISKS):
        base = Visit(day, context)
        rite = perform(base)
        draws = Conditions(rng.random(), rng.random(), rng.random())
        control = encounter(base, draws)
        active = encounter(rite, draws)
        if encounter(rite, draws, connected=False) != control:
            raise RuntimeError("paired control mismatch")
        rows.append({"day": day, "context": context, "draws": vars(draws),
                     "invocations": rite.events.count(WORD), "closing": rite.events.count(CLOSING),
                     "control": control, "ritual": active,
                     "changed": control["action"] != active["action"]})
    return {"seed": str(seed), "pairs": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, help="replay a previous batch")
    args = parser.parse_args()
    print(json.dumps(batch(secrets.randbits(128) if args.seed is None else args.seed),
                     ensure_ascii=False, indent=2))
