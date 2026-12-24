"""One source-exposed Bagua lesson, three counterexamples, no model calls."""
from dataclasses import dataclass, replace
import json
from pathlib import Path

from tools import nasu_arcane_transfer as arcane

HERE = Path(__file__).resolve().parent
KEY, SOURCE = arcane.read_source(HERE / "lesson.json")
RINGS = ("prenatal", "postnatal")
RULES = ("clockwise", "origin", "positions", "patterns")


@dataclass(frozen=True)
class Cue:
    symbol: str
    number: int
    bits: str


def page(ring):
    row = SOURCE[ring]
    return tuple(Cue(name, num, SOURCE["patterns"][name])
                 for name, num in zip(row["symbols"], row["numbers"], strict=True))


def accepts(rule, ring, candidate):
    """Nested checks in clockwise page order, starting at page top."""
    if rule not in RULES or ring not in RINGS:
        raise ValueError("unknown rule or ring")
    if len(candidate) != 8 or any(type(c) is not Cue or type(c.number) is not int
                                  or type(c.symbol) is not str or type(c.bits) is not str
                                  for c in candidate):
        return False
    if {c.symbol for c in candidate} != set(SOURCE["patterns"]):
        return False
    if {c.bits for c in candidate} != set(SOURCE["patterns"].values()):
        return False
    if any(c.number != (candidate[i - 1].number % 8) + 1
           for i, c in enumerate(candidate)):
        return False
    reference = page(ring)
    checks = (True,
              all(x.number == y.number for x, y in zip(candidate, reference)),
              all(x.symbol == y.symbol for x, y in zip(candidate, reference)),
              all(x.bits == y.bits for x, y in zip(candidate, reference)))
    return all(checks[:RULES.index(rule) + 1])


def examples(ring):
    """R08 numbering miss, then two authored faults. Other ring uses different faults."""
    row = page(ring)
    if ring == "postnatal":
        labels = SOURCE["postnatal_prelookup"]
        a, b = 1, 4
    else:
        labels = [c.number % 8 + 1 for c in row]
        a, b = 2, 7
    shifted = tuple(replace(c, number=n) for c, n in zip(row, labels, strict=True))
    swapped = list(row)
    swapped[a] = replace(row[b], number=row[a].number)
    swapped[b] = replace(row[a], number=row[b].number)
    inverted = tuple(replace(c, bits=c.bits[::-1]) if ring == "postnatal"
                     or c.symbol in ("Gen", "Zhen") else c for c in row)
    return (("offset", shifted), ("swap", tuple(swapped)), ("lines", inverted))


def record():
    """Deterministic receipts compatible with Arcane's existing context reader."""
    applications = []
    for i, ((fault, candidate), task) in enumerate(
            zip(examples("postnatal"), arcane.STAGES, strict=True), 1):
        passed = [r for r in RULES if accepts(r, "postnatal", candidate)]
        observation = {"fault": fault, "false_accepts": passed}
        applications.append({"attempt": i, "task": task, "mode": "offline_rule_test",
                             "model": None, "answer": json.dumps(observation, sort_keys=True)})
    return {"schema": "nasu-arcane-transfer/1", "status": "provisional",
            "source_file": "lesson.json", "source_sha256": KEY,
            "lesson_excerpt": json.dumps(SOURCE, ensure_ascii=False),
            "applications": applications}


def recall(directory=HERE / "memory"):
    """Read a single local fixture. No free text can specify an action or a rule."""
    expected = record()
    files = list(directory.glob("*.json"))
    if files != [directory / "practice.json"] or arcane.read_source(files[0])[1] != expected:
        raise ValueError("unexpected offline practice receipt")
    matches = arcane.context(directory, "Bagua")["matches"]
    answers = [a["answer"] for a in expected["applications"]]
    if matches != [{"source_sha256": KEY, "lesson_excerpt": expected["lesson_excerpt"],
                    "applications": answers}]:
        raise ValueError("missing, ambiguous or unreproducible Arcane lesson")
    remaining = list(RULES)
    choices = [remaining[0]]
    for answer in matches[0]["applications"]:
        errors = json.loads(answer)["false_accepts"]
        remaining = [r for r in remaining if r not in errors]
        if not remaining:
            raise ValueError("no consistent rule")
        choices.append(remaining[0])
    return choices


def score(rule, pages):
    """Bind the plan to both reference pages even if a weaker rule is supplied."""
    if len(pages) != 2:
        raise ValueError("both pages required")
    result = []
    for name, row in zip(RINGS, pages):
        if not (accepts(rule, name, row) and accepts("patterns", name, row)):
            raise ValueError("unverified cue sequence")
        result.extend((name, cue) for cue in sorted(row, key=lambda x: x.number))
    return tuple(result)


if __name__ == "__main__":
    print(json.dumps(record(), ensure_ascii=False, indent=2))
