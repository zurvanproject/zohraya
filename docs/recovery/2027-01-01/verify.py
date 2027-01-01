"""Offline file comparison only. No imports from the supplied data directory."""
import hashlib
import json
from pathlib import Path
import sys

def main(folder):
    root = Path(folder).resolve(strict=True)
    data = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8"))
    rows = data["files"]
    if data["source_commit"] != "310fc6683f06099ebab5b80b0679ebc1a1d26362" or len(rows) != 25 or len({r["path"] for r in rows}) != 25:
        raise ValueError("Unexpected manifest version or count")
    good = 0
    for row in rows:
        rel = Path(row["path"])
        p = root / rel
        if rel.is_absolute() or ".." in rel.parts or p.resolve() != p or not p.is_file():
            print("MISSING_OR_UNSAFE", rel)
            continue
        if p.stat().st_size > 16000000 or hashlib.sha256(p.read_bytes()).hexdigest() != row["sha256"]:
            print("MISMATCH", rel)
            continue
        good += 1
    print(f"{good}/{len(rows)} selected files match. No server data tested.")
    return int(good != len(rows))

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass one directory containing the selected files")
    raise SystemExit(main(sys.argv[1]))
