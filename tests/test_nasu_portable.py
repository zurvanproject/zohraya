"""Synthetic fixture only. No production connection or key needed."""
import importlib.util
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

spec = importlib.util.spec_from_file_location("portable", Path(__file__).resolve().parents[1]/"tools/nasu_portable.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class Portable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537,key_size=3072)

    def setUp(self):
        self.addCleanup(os.umask,os.umask(0o077))
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        self.home=self.base/"state"
        self.active=self.home/"migration/working/test/awake.sqlite3"
        self.private=self.base/"demo.pem"
        self.private.write_bytes(self.key.private_bytes(serialization.Encoding.PEM,
                                 serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        paths=[self.active]+[self.home/v for v in list(p.KNOWN.values())[:5]]
        for path in paths:
            path.parent.mkdir(parents=True,exist_ok=True)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("create table control(name,value)")
                db.execute("insert into control values('schema','tadash-awake/1')")
                for table in ("ticks","evidence","questions","ledger"):
                    db.execute("create table "+table+"(value)")
                    db.execute("insert into "+table+" values('synthetic-record-42')")
        self.report=self.home/"migration/latest-import.json"
        self.report.write_text(json.dumps({"working_db":str(self.active)}))
        stale=self.home/"awake-stage/awake.sqlite3"
        stale.parent.mkdir()
        stale.write_bytes(b"stale")

    def test_online_backup_and_both_restore_paths(self):
        with closing(sqlite3.connect(self.active)) as writer:
            writer.execute("pragma journal_mode=wal")
            writer.execute("insert into ticks values('newest')")
            writer.commit()
            archive,meta,key=p.export(self.home,self.base,self.key.public_key())
            self.assertEqual(writer.execute("select count(*) from ticks").fetchone()[0],2)
        self.assertEqual(len(meta["files_sha256"]),6)
        self.assertEqual(archive.stat().st_mode&0o777,0o600)
        self.assertEqual(key.stat().st_mode&0o777,0o600)
        self.assertNotIn(b"synthetic-record-42",archive.read_bytes())
        self.assertNotIn(key.read_bytes(),archive.read_bytes())
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(sorted(z.namelist()),["data.aesgcm","recipient.oaep"])
        self.home.rename(self.base/"offline")
        for owner,path in [(True,self.private),(False,key)]:
            out=self.base/str(owner)
            self.assertEqual(p.restore(archive,path,out,owner),meta)
            with closing(sqlite3.connect(out/"awake.sqlite3")) as db:
                self.assertEqual(db.execute("select count(*) from ticks").fetchone()[0],2)
            with self.assertRaisesRegex(RuntimeError,"destination-exists"):
                p.restore(archive,path,out,owner)

    def test_wrong_key_and_changed_archive(self):
        archive,meta,key=p.export(self.home,self.base,self.key.public_key())
        bad=self.base/"bad"
        bad.write_bytes(os.urandom(32))
        out=self.base/"out"
        from cryptography.exceptions import InvalidTag
        with self.assertRaises(InvalidTag):
            p.restore(archive,bad,out,False)
        with zipfile.ZipFile(archive) as z:
            c=z.read("data.aesgcm")
            w=z.read("recipient.oaep")
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("data.aesgcm",c[:-1]+bytes([c[-1]^1]))
            z.writestr("recipient.oaep",w)
        with self.assertRaises(InvalidTag):
            p.restore(archive,self.private,out,True)
        self.assertFalse(out.exists())

    def test_escape_and_symlink(self):
        self.report.write_text(json.dumps({"working_db":str(self.base/"outside")}))
        with self.assertRaisesRegex(RuntimeError,"invalid-active-db"):
            p.inventory(self.home)
        self.report.unlink()
        with self.assertRaisesRegex(RuntimeError,"uncertain-active-db"):
            p.inventory(self.home)
        self.report.write_text(json.dumps({"working_db":str(self.active)}))
        self.active.unlink()
        self.active.symlink_to(self.private)
        with self.assertRaisesRegex(RuntimeError,"unsafe-file"):
            p.inventory(self.home)

    def test_corrupt_db_blocks_publication(self):
        self.active.write_bytes(b"invalid")
        with self.assertRaises(sqlite3.DatabaseError):
            p.export(self.home,self.base,self.key.public_key())
        self.assertFalse(list(self.base.glob("*.zip")))

    def test_actual_public_recipient_local_verification(self):
        pub=serialization.load_pem_public_key(p.PUBLIC)
        self.assertEqual(pub.key_size,3072)
        archive,meta,key=p.export(self.home,self.base,pub)
        self.assertEqual(p.restore(archive,key,self.base/"trial",False),meta)


if __name__=="__main__":
    unittest.main()
