"""Two bounded software-body steps with durable DIOS feedback; no live actuators."""
import json
from pathlib import Path

from .host import BodyLoop
from examples.dios_nous.cognition import CognitiveSession, EvidenceEvent
from examples.dios_nous.integration import critical_review


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def review(memory, claim):
    return critical_review(memory, scope=1, claim=claim, as_of=claim, proposal="A")


def run(directory):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    body = directory / "body.sqlite"
    ledger = directory / "dios.sqlite"
    anchor = directory / "dios.anchor"
    with BodyLoop.start(body, fixture="sleep", mode="bounded", max_actions=2) as loop:
        observation = loop.observe()
        first = loop.step(decision_id="dios-before", duration_s=.1, preferred_action="walk")
        require(first["status"] == "complete" and not first["replayed"], "first_step_incomplete")
        require(first["requested_action"] == "walk" and first["actual_action"] == "protect",
                "unexpected_sleep_fixture_outcome")
        require(first["expected_outcome_matched"] is False, "feedback_mismatch")
    with CognitiveSession(ledger, anchor) as memory:
        memory.append(EvidenceEvent(1, 1, 1, "B", 1, 1))
        initial = review(memory, 1)
        require(initial["evidence_review"]["decision"] == "B", "dissent_not_recorded")
        require(not initial["execution_permitted"], "unexpected_execution_permission")
    # Open both databases again. A persisted negative outcome is advisory
    # input for the second, explicitly bounded local simulation step.
    with CognitiveSession(ledger, anchor) as memory:
        recovered = review(memory, 1)
        require(recovered["evidence_review"]["decision"] == "B", "dissent_not_recovered")
        require(recovered["evidence_review"]["verdict"] == "DISSENT", "unexpected_review")
        preferred = "observe"
        with BodyLoop(body) as loop:
            require(loop.status()["actions_remaining"] == 1, "budget_not_preserved")
            loop.observe()
            second = loop.step(decision_id="dios-after", duration_s=.1, preferred_action=preferred)
            require(second["status"] == "complete" and not second["replayed"], "second_step_incomplete")
            require(second["requested_action"] == preferred and second["actual_action"] == preferred,
                    "advisory_change_not_observed")
            require(second["expected_outcome_matched"] is True, "second_feedback_mismatch")
            status = loop.status()
            require(status["completed_cycles"] == 2 and status["actions_remaining"] == 0,
                    "unexpected_budget_or_cycles")
            require(not status["unresolved_running"], "unresolved_body_execution")
        memory.append(EvidenceEvent(2, 1, 2, "A", 2, 1))
        after = review(memory, 2)
        require(after["evidence_review"]["decision"] == "A", "second_outcome_not_recorded")
    summary = {"schema": "nasuraya-dios-body-memory-rehearsal/1",
               "status": "completed", "scope": "synthetic_software_body_fixture",
               "before": first, "first_review": initial, "recovered_review": recovered,
               "after": second, "second_review": after, "body_status": status,
               "original_observation": observation, "advisory_preference": preferred,
               "real_body_actuation": False, "external_actions_taken": 0}
    (directory / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    return summary
