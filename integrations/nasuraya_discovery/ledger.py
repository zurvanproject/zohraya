"""Offline novelty ledger for the one-item discovery report. Python 3.10+."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

DOI = re.compile(r'10\.\d{4,9}/[-a-z0-9._;()/:]{1,160}', re.ASCII)


def ingest(database, report):
    """Deduplicate by normalized DOI, keeping the union of all observed sources."""
    if report.get("schema") != "zohraya.discovery.v1":
        raise ValueError("unexpected report type")
    keys = {}
    for item in report["reading_list"]:
        key = item["doi"].strip().lower()
        via = set(item["via"])
        if not DOI.fullmatch(key) or not via or via - {"OpenAlex", "Crossref"}:
            raise ValueError("invalid DOI or source")
        keys.setdefault(key, set()).update(via)
    if len(keys) != report["unique_dois"]:
        raise ValueError("incomplete report")
    db = sqlite3.connect(database, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS evidence "
                   "(doi TEXT NOT NULL, provider TEXT NOT NULL, PRIMARY KEY (doi,provider))")
        new = []
        for key in sorted(keys):
            if not db.execute("SELECT 1 FROM evidence WHERE doi=?", (key,)).fetchone():
                new.append(key)
            db.executemany("INSERT OR IGNORE INTO evidence VALUES (?,?)",
                           [(key, s) for s in sorted(keys[key])])
        total, pairs = db.execute("SELECT count(DISTINCT doi), count(*) FROM evidence").fetchone()
        db.commit()
        return dict(new=new, total=total, provenance_pairs=pairs)
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("input", type=Path, help="JSON item, one-item n8n array, or - for stdin")
    args = parser.parse_args()
    obj = json.load(sys.stdin) if str(args.input) == "-" else json.loads(args.input.read_text(encoding="utf-8"))
    if isinstance(obj, list):
        obj, = obj
    print(json.dumps(ingest(args.database, obj), indent=2))
