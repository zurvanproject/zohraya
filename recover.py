"""Offline recovery entry point. Run with python3 -I -B recover.py --help."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))


def portable(args):
    import nasu_portable as db

    src = db.safe(args.archive.absolute())
    limit = db.LIMIT + 2097152
    if src.stat().st_size > limit + 64 * 1024**2:
        raise ValueError("archive size")
    with tempfile.TemporaryDirectory(dir=args.destination.parent) as tmp:
        with zipfile.ZipFile(src) as z:
            name = "Nasu-Encrypted.zip"
            if name in z.namelist():
                if z.namelist().count(name) != 1 or z.getinfo(name).file_size > limit:
                    raise ValueError("ambiguous or oversized payload")
                # Ignore all other members, including bundled scripts.
                src = Path(tmp).resolve() / name
                src.write_bytes(z.read(name))
        meta = db.restore(src, (args.private_key or args.local_key).absolute(),
                          args.destination.absolute(), bool(args.private_key))
    return dict(status="RESTORED_INACTIVE", activation=False, scope="sqlite",
                created_utc=meta["created_utc"], databases=sorted(meta["files_sha256"]))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path, help="Drive kit or encrypted SQLite ZIP")
    source.add_argument("--source", type=Path, help="trusted flat snapshot directory")
    source.add_argument("--snapshot", help="full trusted Restic snapshot ID")
    keys = parser.add_mutually_exclusive_group()
    keys.add_argument("--private-key", type=Path)
    keys.add_argument("--local-key", type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    if bool(args.archive) != bool(args.private_key or args.local_key):
        parser.error("provide one key path only for --archive")
    try:
        if args.archive:
            report = portable(args)
        else:
            from nasu_shell_migrate import stage
            args.max_age_hours = 48
            report = stage(args)
        print(json.dumps(report, sort_keys=True))
    except Exception as exc:
        print(json.dumps(dict(status="STOPPED", error=type(exc).__name__)), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
