"""Reopen the database in a new process per report. No API calls or credentials."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sample = json.loads((ROOT / "observations.json").read_text(encoding="utf-8"))
providers = ("Crossref", "OpenAlex")


def run(directory, pairs, db="seen"):
    reading = [{"doi": doi, "via": [source]} for source, doi in pairs]
    report = {"schema": "zohraya.discovery.v1", "reading_list": reading,
              "unique_dois": len({doi.lower() for _, doi in pairs})}
    path = Path(directory) / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return json.loads(subprocess.check_output(
        [sys.executable, ROOT / "ledger.py", Path(directory) / db, path], text=True))


def main():
    pairs = [(p, d) for p in providers for d in sample[p]]
    with tempfile.TemporaryDirectory() as td:
        live_replay = [run(td, pairs) for _ in sample["runs"]]
        counts = [len(r["new"]) for r in live_replay]
        assert counts == [19, 0, 0]
        assert all(r["total"] == 19 and r["provenance_pairs"] == 20 for r in live_replay)
        print("Rows across three samples:", len(pairs) * len(counts))
        print("Run-only DOI counts:", [r["unique_dois"] for r in sample["runs"]])
        print("New after reopening:", counts)
        # Controlled outage and source recovery. A new DOI on the final run is synthetic.
        stages = [pairs[:10], list(reversed(pairs)), pairs + [
            ("OpenAlex", "10.1000/synthetic-example"), ("Crossref", pairs[2][1].upper())]]
        rows = [run(td, stage, "faults") for stage in stages]
        recovery = [len(r["new"]) for r in rows]
        assert recovery == [10, 9, 1]
        assert rows[-1]["new"] == ["10.1000/synthetic-example"]
        assert rows[-1]["provenance_pairs"] == 21
        print("Simulated outage, recovery and one synthetic DOI:", recovery)


if __name__ == "__main__":
    main()
