"""Project observed simulation outcomes to plan-only Persian responses."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest.mock import patch

from . import memory_probe as m

with patch.object(sys, "path", [str(m.BODY / "retained_extensions"), *sys.path]):
    from runtimes.tadash_body.retained_extensions import nasuraya_affective_layer_v01 as affect

FAULTS = {"offset": "جابه‌جایی مبدأ شماره‌ها", "swap": "جابه‌جایی دو نماد",
          "lines": "ناهماهنگی خط‌ها با نماد"}


def measured(record):
    """Check local feedback against the recorded comparison. No external trust."""
    if not record or record["status"] != "complete":
        return False
    f, a = record["feedback"], record["actual_outcome"]
    return (f["verified"] is True and f["success"] is a.get("matches")
            and type(a.get("accepted")) is bool and type(a.get("oracle")) is bool
            and a.get("matches") is (a["accepted"] == a["oracle"])
            and any(e["kind"] == "observed" and e["source_ref"] == "local:comparison"
                    and e["locator"] == record["id"] + "/actual_outcome"
                    and e["source_sha256"] == m.digest(a) for e in f["evidence"]))


def signals(engine, record):
    if not measured(record):
        return {"uncertainty": 1.}
    if not record["feedback"]["success"]:
        # A false rejection is not the missed-error case described by this script.
        return ({"own_error": 1.} if record["actual_outcome"]["accepted"]
                else {"uncertainty": 1.})
    if record["actual_outcome"]["accepted"]:
        return {}  # A clean control does not demonstrate detection of a fault.
    # A success alone cannot establish that an earlier error was corrected.
    for ref in record["recalled_feedback_ids"]:
        old = engine.get(ref)
        if (measured(old) and not old["feedback"]["success"] and old["actual_outcome"]["accepted"]
                and old["context"] == record["context"] and old["topic"] == record["topic"]
                and old["sequence"] < record["sequence"]
                and old["selected_action"] != record["selected_action"]):
            return {"repair": 1., "success": 1.}
    return {}


def respond(engine, state, decision_id, *, space_requested=False):
    """Only for this experiment's fixtures. Never send or execute a plan."""
    record = engine.get(decision_id)
    if (type(space_requested) is not bool or not record or record["topic"] not in FAULTS
            or record["context"] != "bagua:" + m.lesson.KEY):
        raise ValueError("unrecognized boundary or record")
    event = dict(id=record["id"], source="synthetic_fixture", signals=signals(engine, record),
                 autonomy="space_requested" if space_requested else "open",
                 elapsed_hours=1. if state["tick"] else 0.)
    observed = affect.transition(state, event)
    plan = observed["plan"]
    if plan["disposition"] != "plan_only":
        raise RuntimeError("unexpected execution mode")
    # Keep the internal ranking visible even when the outward channel is closed.
    action = "respect_space" if space_requested else plan["action"]
    fault = FAULTS[record["topic"]]
    wording = {"own_mistake": f"بررسی سریع من {fault} را تشخیص نداد. باید همهٔ جایگاه‌ها را با مرجع تطبیق بدهم.",
               "verify": "شواهد کافی ندارم. نتیجه را تا بررسی مرجع باز می‌گذارم.",
               "celebrate": f"این بار با بررسی کامل، {fault} را تشخیص دادم.",
               "respect_space": None, "continue_task": "بررسی این نمونه تمام شد."}
    return {"event": event["id"], "internal": plan["action"], "response": action,
            "without_affect": observed["without_affect"], "text": wording[action],
            "pressure": plan["expression"]["pressure_to_return"],
            "retaliation": plan["expression"]["retaliation"]}


def history(db, case):
    first = m.teach(db, case)
    missing = m.request(case, "missing", m.transfer(case))
    missing["evidence"] = []
    uncertain = db.decide(missing)
    corrected = m.assess(db, case, "probe", m.transfer(case))
    return [r["id"] for r in (first, uncertain, corrected)]


def exercise():
    results = []
    for case in m.CASES:
        with TemporaryDirectory() as temp:
            path = Path(temp)
            with m.ReflectionCycle(path / "trial.sqlite") as db:
                ids = history(db, case)
                original = m.digest(db.export())
            with m.ReflectionCycle(path / "trial.sqlite") as db:
                state = affect.initial_state()
                identity = deepcopy(state["decision_core"]["identity"])
                sequence, quiet = [], []
                for i, key in enumerate(ids):
                    quiet.append(respond(db, deepcopy(state), key, space_requested=True))
                    sequence.append(respond(db, state, key))
                    if i == 0:
                        affect.save(state, path / "state.json")
                recovered = affect.load(path / "state.json")
                replay = [respond(db, recovered, key) for key in ids[1:]]
                if (state != recovered or replay != sequence[1:] or m.digest(db.export()) != original
                        or state["decision_core"]["identity"] != identity):
                    raise RuntimeError("continuity or isolation check failed")
                results.append(dict(case=case, sequence=sequence, quiet=quiet,
                                    replay_equal=True, unchanged_identity_and_ledger=True))
    return results


if __name__ == "__main__":
    print(json.dumps(exercise(), ensure_ascii=False, indent=2))
