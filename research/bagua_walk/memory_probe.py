"""Paired, offline selection of a Bagua checker after a process restart.

The evidence is local and synthetic. No external actions, user ledgers or models.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.nasu_self_knowledge_lab import calibration_preview
from . import lesson

ROOT = Path(__file__).resolve().parents[2]
BODY = ROOT / "runtimes/tadash_body"
with patch.object(sys, "path", [str(BODY), *sys.path]):
    from runtimes.tadash_body.reflection_cycle import ReflectionCycle, digest

CASES = ("offset", "swap", "lines")
SOURCE = "research/bagua_walk/lesson.json"
# Fixed reference order from the project's R04 transcription. The oracle below
# does not call the validator or read its result.
ORDERS = {"prenatal": "Xun Kan Gen Kun Zhen Li Dui Qian".split(),
          "postnatal": "Zhen Xun Li Kun Dui Qian Kan Gen".split()}
TOP = {"prenatal": 8, "postnatal": 3}
BITS = dict(Qian="111", Zhen="100", Kan="010", Gen="001",
            Kun="000", Xun="011", Li="101", Dui="110")


def oracle(ring, page):
    order = ORDERS[ring]
    return tuple((c.number, c.symbol, c.bits) for c in page) == tuple(
        (1 + n % 8, order[n % 8], BITS[order[n % 8]])
        for n in range(TOP[ring] - 1, TOP[ring] + 7))


def transfer(case):
    """Fixed prenatal probes, different from the postnatal demonstrations."""
    row = list(lesson.page("prenatal"))
    if case == "offset":
        return tuple(replace(c, number=(c.number + 3) % 8 + 1) for c in row)
    if case == "swap":
        x, y = row[0], row[3]
        row[0], row[3] = replace(y, number=x.number), replace(x, number=y.number)
    elif case == "lines":
        x, y = row[1], row[5]
        row[1], row[5] = replace(x, bits=y.bits), replace(y, bits=x.bits)
    else:
        raise ValueError("unrecognized transfer case")
    return tuple(row)


def witness():
    raw = (ROOT / SOURCE).read_bytes()
    if sha256(raw).hexdigest() != lesson.KEY:
        raise ValueError("source changed during exercise")
    return dict(id="ring", kind="observed", source_ref=SOURCE,
                locator="patterns, prenatal and postnatal", source_sha256=lesson.KEY,
                claim={"key": "reference", "value": lesson.KEY})


def request(case, phase, row):
    quick = lesson.RULES[CASES.index(case)]
    source = witness()
    choices = []
    for name, cost in ((quick, 0), ("patterns", .5)):
        score = dict(consequences=[dict(probability=1, harm=0, benefit=1, cost=cost)],
                     respect=.5, honesty=.5, balance=.5, dignity=.5,
                     compassion=.5, disharmony=0)
        choices.append(dict(id=name, score=score, claims=[source["claim"]],
                            requires_evidence=["ring"], requires_tools=[],
                            violates_goals=[], expected_outcome={"matches": True}))
    return dict(id=f"{case}-{phase}", context="bagua:" + lesson.KEY, topic=case,
                goal="Classify the page against the fixed transcription", goals=[],
                at_utc="2026-12-24T00:00:00Z" if phase == "teach" else "2026-12-24T01:00:00Z",
                execution={"page": [asdict(c) for c in row]}, evidence=[source],
                tools={}, actions=choices)


def assess(engine, case, phase, row, *, verified=True):
    ring = "postnatal" if phase == "teach" else "prenatal"
    task = request(case, phase, row)
    decision = engine.decide(task)
    rule = decision["selected_action"]
    if rule is None:
        raise ValueError("missing reference or no eligible check")
    valid = lesson.accepts(rule, ring, row)
    expected = oracle(ring, row)
    outcome = {"matches": valid == expected, "accepted": valid, "oracle": expected}
    # This record describes the measured in-process comparison, not a quotation.
    observed = dict(id="comparison", kind="observed", source_ref="local:comparison",
                    locator=task["id"] + "/actual_outcome", source_sha256=digest(outcome),
                    claim={"key": "matches", "value": outcome["matches"]})
    return engine.complete(task["id"], outcome, verified=verified, evidence=[observed],
                           reason="Local comparison with the fixed transcription")


def teach(engine, case, *, verified=True):
    lesson.recall()  # Recompute and validate the Arcane receipt before using it.
    row = dict(lesson.examples("postnatal"))[case]
    return assess(engine, case, "teach", row, verified=verified)


def probe(db, case, recall):
    """Open one identical snapshot per arm. The two arms have the same options."""
    with ReflectionCycle(db, use_memory=recall) as engine:
        # Evaluation outcomes stay out of the verified training index.
        result = assess(engine, case, "probe", transfer(case), verified=False)
        clean = assess(engine, case, "clean", lesson.page("prenatal"), verified=False)
        absent = request(case, "missing", transfer(case))
        absent["evidence"] = []
        abstain = engine.decide(absent)["selected_action"] is None
        return dict(check=result["selected_action"], correct=result["actual_outcome"]["matches"],
                    accepted_clean=clean["actual_outcome"]["accepted"],
                    recalled=result["recalled_feedback_ids"], no_reference_abstains=abstain,
                    same_request=digest(result["request"]))


def run_case(case, folder):
    directory = Path(folder)
    with ReflectionCycle(directory / "source.sqlite") as engine:
        demo = teach(engine, case)
        if demo["feedback"]["success"] or demo["selected_action"] != lesson.RULES[CASES.index(case)]:
            raise RuntimeError("expected the declared counterexample")
        for arm in ("off", "on"):
            engine.backup(directory / (arm + ".sqlite"))
    arms = {}
    for arm in ("off", "on"):
        # The worker receives a disposable backup, never a path to a user ledger.
        out = subprocess.run([sys.executable, "-B", "-m", "research.bagua_walk.memory_probe",
                              case, arm], cwd=ROOT, input=(directory / (arm + ".sqlite")).read_bytes(),
                             capture_output=True, timeout=30, check=True)
        arms[arm] = json.loads(out.stdout)
    if arms["off"]["same_request"] != arms["on"]["same_request"]:
        raise RuntimeError("paired requests differ")
    return {"case": case, **arms}


def exercise():
    rows = []
    for case in CASES:
        with TemporaryDirectory() as folder:
            rows.append(run_case(case, folder))
    # A separate diagnostic about the FAST method on an equal mix of clean and
    # faulty pages. Do not assign these probabilities to the native ranker.
    diagnostics = {}
    for name, p in (("uniform_prior", .5), ("one_negative_laplace", 1 / 3)):
        grades = []
        for record in rows:
            for field in ("correct", "accepted_clean"):
                grades.append(dict(id=f"{record['case']}.{field}", confidence=p,
                                   correct=record["off"][field], grader="independent_fixed_rubric"))
        diagnostics[name] = calibration_preview(grades)
    return dict(scope="offline, source-exposed", trials=rows, quick_check_diagnostic=diagnostics)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(exercise(), indent=2))
    elif len(sys.argv) == 3 and sys.argv[1] in CASES and sys.argv[2] in ("off", "on"):
        arm = sys.argv[2]
        raw = sys.stdin.buffer.read(1_048_577)
        if not raw.startswith(b"SQLite format 3\x00") or len(raw) > 1_048_576:
            raise SystemExit("invalid experiment backup")
        with TemporaryDirectory() as work:
            path = Path(work) / "copy.sqlite"
            path.write_bytes(raw)
            print(json.dumps(probe(path, sys.argv[1], arm == "on")))
    else:
        raise SystemExit("run without arguments for the isolated experiment")
