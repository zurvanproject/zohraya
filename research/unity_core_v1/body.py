"""Read one synthetic controller handoff; never choose a command or step a body."""
from dataclasses import replace

from .contract import Envelope, VERSION, finite, label

POSTURE_REV = "ea46f33508c4af7dc0b97616f44058b10c489a52"


def observe_handoff(goal, selected, before, after, *, episode, tick, invalidation_ref=None):
    """Native V06 value objects on the retained body import path, fixture time in seconds.

    episode/tick identifies a fixture producer's transition; replay is not a new witness.
    Producers must not reuse that coordinate for a different transition.
    """
    from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08.body_v06.posture_step import (
        COMMANDS, PHASES, GaitEnvironment, PostureState,
    )
    if not label(episode) or len(episode) > 100 or type(tick) is not int or tick < 1:
        raise ValueError("invalid fixture coordinate")
    if type(goal) is not GaitEnvironment or type(selected) is not GaitEnvironment:
        raise ValueError("native gait inputs required")
    if (goal.command not in COMMANDS or selected.command not in COMMANDS
            or selected != replace(goal, command=selected.command)):
        raise ValueError("invalid command or altered disturbance")
    if type(before) is not PostureState or type(after) is not PostureState:
        raise ValueError("native posture snapshots required")
    if (before.phase not in PHASES or after.phase not in PHASES or before.phase == "failed"
            or not finite(before.time_s) or not finite(after.time_s)
            or not 0 <= before.time_s < after.time_s):
        raise ValueError("terminal predecessor or invalid fixture clock/phase")
    deltas = []
    for field in ("walk_steps", "protective_steps"):
        x, y = getattr(before, field), getattr(after, field)
        if type(x) is not int or type(y) is not int or not 0 <= x <= y:
            raise ValueError("invalid touchdown counter")
        deltas.append(y-x)
    if sum(deltas) > 1 or (after.phase == "failed" and any(deltas)):
        raise ValueError("inconsistent single-tick touchdown")
    fields = (("goal", "fixture.requested_walk", goal.command == "walk", before.time_s),
              ("selection", "fixture.selected_walk", selected.command == "walk", before.time_s),
              ("walk", "fixture.walk_touchdown", bool(deltas[0]), after.time_s),
              ("protective", "fixture.protective_touchdown", bool(deltas[1]), after.time_s),
              ("terminal", "fixture.terminal_phase", after.phase == "failed", after.time_s))
    return tuple(Envelope(VERSION, "Body/Cerebellum", episode, stream,
                          str(tick), tick, "fixture:body-elapsed-s", float(t), POSTURE_REV,
                          "offline_fixture", topic, int(value), "fixture:body:" + episode,
                          None, "A conflicting native field or counter delta refutes this projection.",
                          invalidation_ref) for stream, topic, value, t in fields)
