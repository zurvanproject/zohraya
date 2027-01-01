#!/usr/bin/env python3
"""Portable, encrypted SQLite export. Offline, no network or service changes.
Run with python3 -I -B. The private key must stay outside this archive.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import time
import zipfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Same offsite recipient as tools/migration/recovery-public.xml at 79bdc83.
PUBLIC = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAn0MFljm8d4VuWQTzSvk5
2OXYUUPh0Qq05ki4vjan3DCpRFYVp9vrjLUv7/dAIO3HGj/1f3cl/8UpBsHyciDt
5j2jTDgqGzUMTz2+0rjQrttaVeVK6gw0Pa7Q0Ppe9f7f6UQA3EM2GhSZhXwwjDU0
+va8YstTcd6GlDv1kzG+++I58Ke7FQmHiExF+ULSHLf3XJItOkq7Qtc6yVgeYge5
Wtjt0sq8jasi9+4MsuAHud+kKXtaBzJozR+hxz4YpWNKtx6qfBZxCaFKqiMq7uu/
FUUCNt83eb5vYLor1kjWEuV9sMK8rJRqyHU1OuosS3i4ogO0kIB/G2tHLaEdnWHy
wMmln7Cp2IijeSQPE/+TSqLUBNxw+15FNwrMK+03vK30fntcAlIqRpeOZsyEw9ca
T/WpuPq9NBvgSTcLRPq/T1ygekMyl0Xmzs6mHsxTp96+r0HjiSxoLTPqO2LbRVdU
ZZdcidPfzuhBXI7MY+ZJa3TT7UDp440K5IJU6tkiYZaRAgMBAAE=
-----END PUBLIC KEY-----
"""
DOMAIN = b"nasuraya-portable/1"
LIMIT = 192 * 1024 * 1024
HOME = Path("/var/lib/nasuraya")
KNOWN = {
    "continuity.sqlite3":"continuity/continuity.sqlite3",
    "cognitive-growth.sqlite3":"cognitive-growth/cycles.sqlite3",
    "frontier.sqlite3":"frontier-lab/frontier.sqlite3",
    "zurvan-lab.sqlite3":"zurvan-world-lab/lab.sqlite3",
    "research.sqlite3":"local-research/research.sqlite3",
    "feedback.sqlite3":"learning-lab/feedback.sqlite3",
    "zurvan-perspective.sqlite3":"zurvan-perspective/ledger.sqlite3",
}

def require(value, message):
    if not value:
        raise RuntimeError(message)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def oaep():
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)

def safe(path):
    require(path.is_absolute() and path.resolve(strict=True)==path and path.is_file()
            and path.stat().st_nlink==1, "unsafe-file")
    return path

def inventory(home):
    report = home/"migration/latest-import.json"
    if os.path.lexists(report):
        require(safe(report).stat().st_size <= 65536, "invalid-report")
        active = Path(json.loads(report.read_bytes())["working_db"])
        require(active.parent.parent == home/"migration/working"
                and active.name=="awake.sqlite3", "invalid-active-db")
    else:
        require(not (home/"migration/working").exists(), "uncertain-active-db")
        active = home/"awake-stage/awake.sqlite3"
    pairs = {"awake.sqlite3":safe(active)}
    for name, rel in KNOWN.items():
        p = home/rel
        if name=="continuity.sqlite3" or os.path.lexists(p):
            pairs[name]=safe(p)
    return pairs

def checkdb(path, live=False):
    opts="?mode=ro" if live else "?mode=ro&immutable=1"
    db=sqlite3.connect(path.as_uri()+opts, uri=True, timeout=5)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    return db

def verifydb(path):
    with contextlib.closing(checkdb(path)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"sqlite-integrity")
        require(db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0],
                "empty-database")
        if path.name=="awake.sqlite3":
            require(db.execute("SELECT value FROM control WHERE name='schema'").fetchone()
                    == ("tadash-awake/1",), "awake-schema")
            for table in ("evidence","questions","ticks","ledger"):
                db.execute("SELECT count(*) FROM "+table).fetchone()

def copydb(source,target,limit):
    deadline=time.monotonic()+90
    def progress(_,left,total):
        require(time.monotonic()<deadline, "busy-source")
    with contextlib.closing(checkdb(source,True)) as live:
        size=live.execute("PRAGMA page_size").fetchone()[0]*live.execute("PRAGMA page_count").fetchone()[0]
        require(0 < size <= limit, "size-bound")
        with contextlib.closing(sqlite3.connect(target)) as dest:
            live.backup(dest,pages=256,progress=progress,sleep=0.1)
    verifydb(target)

def capture(home,out):
    originals=inventory(home)
    remaining=LIMIT
    files={}
    for name,src in originals.items():
        target=out/name
        copydb(src,target,remaining)
        remaining -= target.stat().st_size
        require(remaining>=0,"size-bound")
        files[name]=sha(target.read_bytes())
    require(originals==inventory(home),"active-db-changed")
    manifest={"schema":"nasuraya-sqlite-portable/1","files_sha256":files,
              "created_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
              "snapshot_scope":"independent SQLite online backups, no service activation",
              "missing_optional":sorted(set(KNOWN)-set(files))}
    (out/"manifest.json").write_text(json.dumps(manifest,sort_keys=True))
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for name in [*files,"manifest.json"]:
            z.write(out/name,name)
    return buf.getvalue(), manifest

def unpack(raw,out):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=set(z.namelist())
        require(len(names)==len(z.infolist()) and "manifest.json" in names and
                names <= set(KNOWN)|{"awake.sqlite3","manifest.json"} and
                z.getinfo("manifest.json").file_size<=65536 and
                sum(f.file_size for f in z.infolist())<=LIMIT+65536,"archive-shape")
        meta=json.loads(z.read("manifest.json"))
        files=meta["files_sha256"]
        require(meta["schema"]=="nasuraya-sqlite-portable/1" and
                {"awake.sqlite3","continuity.sqlite3"}<=set(files) and
                set(files)==names-{"manifest.json"},"manifest")
        for name,expected in files.items():
            data=z.read(name)
            require(sha(data)==expected,"digest")
            dest=out/name
            with dest.open("xb") as f:
                f.write(data)
            verifydb(dest)
        (out/"manifest.json").write_bytes(z.read("manifest.json"))
        return meta

def seal(raw,key,public):
    nonce=os.urandom(12)
    wrapped=public.encrypt(key,oaep())
    enc=AESGCM(key).encrypt(nonce,raw,DOMAIN+wrapped)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_STORED) as z:
        z.writestr("recipient.oaep",wrapped)
        z.writestr("data.aesgcm",nonce+enc)
    return buf.getvalue()

def unseal(blob,key=None,private=None):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        require(sorted(z.namelist())==["data.aesgcm","recipient.oaep"] and
                z.getinfo("recipient.oaep").file_size==384 and
                z.getinfo("data.aesgcm").file_size <= LIMIT+1048576, "invalid-envelope")
        wrapped=z.read("recipient.oaep")
        if private is not None:
            key=private.decrypt(wrapped,oaep())
        enc=z.read("data.aesgcm")
        require(len(key)==32,"invalid-key")
        return AESGCM(key).decrypt(enc[:12],enc[12:],DOMAIN+wrapped)

def private_dir(path):
    require(path.is_dir() and path.resolve()==path and
            path.stat().st_uid==os.geteuid() and not path.stat().st_mode & 0o077,
            "private-directory-required")

def export(home,folder,public):
    private_dir(folder)
    keydir=folder/".nasu-offline-keys"
    keydir.mkdir(mode=0o700,exist_ok=True)
    private_dir(keydir)
    ident=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(3)
    dest=folder/("Nasu-"+ident+".zip")
    secret=keydir/(ident+".key")
    with tempfile.TemporaryDirectory(dir=folder,prefix=".nasu-build-") as d:
        root=Path(d)
        raw,meta=capture(home,root)
        key=AESGCM.generate_key(bit_length=256)
        candidate=root/"sealed"
        candidate.write_bytes(seal(raw,key,public))
        with secret.open("xb") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
        for _ in range(3):
            with tempfile.TemporaryDirectory(dir=root) as test:
                restored=unpack(unseal(candidate.read_bytes(),secret.read_bytes()),Path(test))
                require(restored==meta,"roundtrip")
        os.link(candidate,dest)
    return dest,meta,secret

def restore(archive,keypath,out,owner):
    require(not os.path.lexists(out),"destination-exists")
    require(safe(archive).stat().st_size<=LIMIT+2097152,"size-bound")
    require(safe(keypath).stat().st_mode & 0o077 == 0,"private-key-permissions")
    material=keypath.read_bytes()
    if owner:
        private=serialization.load_pem_private_key(material,password=None)
        raw=unseal(archive.read_bytes(),private=private)
    else:
        raw=unseal(archive.read_bytes(),key=material)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"snapshot"
        stage.mkdir(mode=0o700)
        meta=unpack(raw,stage)
        out.mkdir(mode=0o700)
        try:
            stage.rename(out)
        except BaseException:
            out.rmdir()
            raise
    return meta

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore",type=Path)
    parser.add_argument("--out",type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--private-key",type=Path)
    mode.add_argument("--local-key",type=Path)
    args=parser.parse_args()
    if args.restore or args.out or args.private_key or args.local_key:
        key=args.private_key or args.local_key
        if not (args.restore and key and args.out):
            parser.error("Need --restore, --out, and a key path")
        meta=restore(args.restore.absolute(),key.absolute(),args.out.absolute(),bool(args.private_key))
        print("RESTORED_INACTIVE",meta["created_utc"],len(meta["files_sha256"]))
    else:
        require(os.geteuid()==0,"needs-server-admin")
        dest,meta,_=export(HOME,Path("/root"),serialization.load_pem_public_key(PUBLIC))
        print("LOCAL_OK   RESTORE 3/3   DB",len(meta["files_sha256"]))
        print("FILE",dest)
        print("SHA256",sha(dest.read_bytes()))
        print("OFFSITE_PENDING   Transfer only the ZIP. Keep keys separate.")

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("STOP",str(exc) if type(exc) is RuntimeError else type(exc).__name__,file=sys.stderr)
        sys.exit(2)
