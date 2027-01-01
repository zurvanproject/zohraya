"""Offline reproduction and exploratory sensitivity analysis for Tadash maxim 20.

Run with Python 3.11+ in isolated mode. The sole argument is an extracted copy
of zurvanproject/zohraya at 228ba914bc9864f06f8611c83b28244a1d388ec4.
Only pinned inputs are copied to a fresh temporary directory. No model or API.
"""
import csv
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

LAB = "examples/tadash_wisdom/"
CORE = "runtimes/tadash_body/"
PINS = {
    LAB + "cases.json": "243b0cc47bba314375dfb3d3f95520456355e5c402ba2f314eaf0f96032a27c4",
    LAB + "experiment.py": "e69e4d7e1ae6de2db8b7e86b24c18f346b2e177e6c02140f55185c00ed663651",
    LAB + "fellow.py": "6aae11b3a6ec632b9a8fd0c0e7646bb70168e3ef8efbf170b79780f5c4235b83",
    LAB + "fellow_cases.json": "659520984e1a6c0ef7a25b0c62919a9d23c28c68f31e6acb33ce139ef95565ca",
    LAB + "fellow_results.json": "d63bc040d58e606c6541c6ccd1339d3612153cddeb723466d4bebf0155e8c3b8",
    LAB + "test_fellow.py": "7e62a02f666b31a72edc5fc6e35157693587c00c21fa2c4ad95199d76053ed41",
    CORE + "decision_core.py": "24d6c8784c154ad22538a19ad7176f9eda4c98524c3a948d1895055e02917c7a",
    CORE + "reflection_cycle.py": "eaa098ed8f92d4fc7fdfcacd02a45b59362e4ddae8fa04bdda7c9893fadb8516",
}


def run(source, temp):
    for name, pin in PINS.items():
        data = (source / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != pin:
            raise ValueError(f"Unexpected input bytes: {name}")
        path = temp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    lab = temp / LAB
    python = [sys.executable, "-I", "-B"]
    actual = subprocess.check_output(python + ["fellow.py"], cwd=lab)
    if actual.replace(b"\r\n", b"\n") != (lab / "fellow_results.json").read_bytes():
        raise ValueError("Original result mismatch")
    subprocess.run(python + ["-c", "import sys,unittest; sys.path.insert(0,'.'); "
                            "unittest.main(module='test_fellow',verbosity=0)"],
                   cwd=lab, check=True)
    sys.path.insert(0, str(lab))
    import fellow

    rows = []
    for case in json.loads(fellow.SOURCE.read_bytes()):
        actions = case["actions"]
        benefits = [a[1] for a in actions]
        if len(actions) != 3 or len(set(benefits)) != 3:
            raise ValueError("Expected three different benefits")
        for perm in itertools.permutations(benefits):
            fixture = dict(case, actions=[[key, score, effect]
                                        for (key, _, effect), score in zip(actions, perm)])
            outcome = fellow.evaluate(fixture, "original")
            expected = outcome["expected"]
            row = {"case": case["id"], "original": int(list(perm) == benefits)}
            for i, (action, score, _) in enumerate(fixture["actions"], 1):
                row[f"action_{i}"] = action
                row[f"benefit_{i}"] = score
            row.update(expected=expected, prior=outcome["prior"], with_20=outcome["with_20"],
                       excluded_20="|".join(sorted(outcome["excluded"])),
                       match_prior=int(outcome["prior"] == expected),
                       match_20=int(outcome["with_20"] == expected))
            rows.append(row)
    for name, subset in [("original", [r for r in rows if r["original"]]), ("all", rows)]:
        print(name, "pairs", len(subset), "matches", sum(r["match_prior"] for r in subset),
              sum(r["match_20"] for r in subset), "changed choices",
              sum(r["prior"] != r["with_20"] for r in subset), file=sys.stderr)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.flags.isolated:
        raise SystemExit("usage: python3 -I -B reproduce.py PATH_TO_EXTRACTED_COMMIT")
    with tempfile.TemporaryDirectory() as d:
        run(Path(sys.argv[1]), Path(d))
