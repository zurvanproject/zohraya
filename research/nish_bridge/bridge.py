"""Offline NISH experiment. All wire data are untrusted bytes."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from secrets import token_bytes
import sqlite3
from struct import Struct
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


# One bounded task: stable ranking of 15 public synthetic scores.
TASK = Struct("!4s16s16s32sQQ15s")
REPLY = Struct("!4s32s15s")
SIG = 64
TTL = 60
SAMPLES = {seed: sha256(f"nish/rank/v1/{seed}".encode()).digest()[:15]
           for seed in (211, 307, 419)}


def raw(key):
    return key.public_bytes(Encoding.Raw, PublicFormat.Raw)


def signed(body, key):
    return body + key.sign(body)


def unpack(frame, layout, tag):
    if type(frame) is not bytes or len(frame) != layout.size + SIG:
        raise ValueError("size")
    kind, *fields = layout.unpack(frame[:-SIG])
    if kind != tag:
        raise ValueError("version")
    return fields


def rank(task, coordinator_public, worker_private, *, clock=time):
    """Simulated worker with a pinned coordinator key and no ledger access."""
    _, _, worker, start, end, scores = unpack(task, TASK, b"NRQ1")
    coordinator_public.verify(task[-SIG:], task[:-SIG])
    if worker != raw(worker_private.public_key()) or scores not in SAMPLES.values():
        raise ValueError("scope")
    if not (start <= int(clock()) < end <= start + TTL):
        raise ValueError("deadline")
    order = bytes(sorted(range(15), key=scores.__getitem__))
    return signed(REPLY.pack(b"NRS1", sha256(task).digest(), order), worker_private)


class Bridge:
    """Trusted local controller. Only receive() consumes a worker frame."""

    def __init__(self, path, issuer, *, clock=time):
        self.path, self.issuer, self.clock = path, issuer, clock
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS grants(
                    id BLOB PRIMARY KEY, worker BLOB NOT NULL,
                    start INTEGER, expiry INTEGER, revoked INTEGER DEFAULT 0);
                CREATE UNIQUE INDEX IF NOT EXISTS active_worker
                    ON grants(worker) WHERE revoked=0;
                CREATE TABLE IF NOT EXISTS jobs(
                    digest BLOB PRIMARY KEY, grant_id BLOB REFERENCES grants(id),
                    start INTEGER, expiry INTEGER, seed INTEGER, scores BLOB);
                CREATE TABLE IF NOT EXISTS receipts(
                    seq INTEGER PRIMARY KEY, digest BLOB UNIQUE REFERENCES jobs(digest),
                    accepted INTEGER NOT NULL);
            """)

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db, int(self.clock())

    def enroll(self, public_key, *, owner_opt_in, seconds):
        """Local operator records prior consent. Never callable over the wire."""
        if owner_opt_in is not True or type(seconds) is not int or not 1 <= seconds <= 3600:
            raise ValueError("consent")
        if not isinstance(public_key, Ed25519PublicKey) or raw(public_key) == raw(self.issuer.public_key()):
            raise ValueError("worker key")
        grant = token_bytes(16)
        with self._transaction() as (db, now):
            db.execute("UPDATE grants SET revoked=1 WHERE expiry<=?", (now,))
            db.execute("INSERT INTO grants(id, worker, start, expiry) VALUES(?,?,?,?)",
                       (grant, raw(public_key), now, now + seconds))
        return grant

    def revoke(self, grant):
        with self._transaction() as (db, _):
            db.execute("UPDATE grants SET revoked=1 WHERE id=?", (grant,))

    def _check_scope(self, db, grant, seed):
        """Subclasses can further restrict a grant within the issuance transaction."""

    def issue(self, grant, seed):
        if type(seed) is not int or seed not in SAMPLES:
            raise ValueError("fixture")
        with self._transaction() as (db, now):
            row = db.execute("""SELECT worker,expiry FROM grants
                WHERE id=? AND revoked=0 AND start<=? AND expiry>?""",
                             (grant, now, now)).fetchone()
            if not row:
                raise ValueError("inactive")
            if db.execute("""SELECT 1 FROM jobs LEFT JOIN receipts USING(digest)
                      WHERE grant_id=? AND expiry>? AND seq IS NULL""", (grant, now)).fetchone():
                raise ValueError("busy")
            self._check_scope(db, grant, seed)
            worker, expiry = row
            end = min(expiry, now + TTL)
            data = SAMPLES[seed]
            task = signed(TASK.pack(b"NRQ1", token_bytes(16), grant, worker, now, end, data),
                          self.issuer)
            db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?)",
                       (sha256(task).digest(), grant, now, end, seed, data))
        return task

    def receive(self, frame):
        """Quarantine in memory. Persist only a locally generated receipt."""
        try:
            digest, order = unpack(frame, REPLY, b"NRS1")
        except ValueError:
            return "format"
        with self._transaction() as (db, now):
            row = db.execute("""SELECT worker, revoked, j.start, j.expiry, scores, seq
                FROM jobs j JOIN grants g ON j.grant_id=g.id
                LEFT JOIN receipts USING(digest) WHERE j.digest=?""", (digest,)).fetchone()
            if not row:
                return "unknown"
            worker, revoked, start, end, scores, seq = row
            try:
                Ed25519PublicKey.from_public_bytes(worker).verify(frame[-SIG:], frame[:-SIG])
            except InvalidSignature:
                return "signature"
            if revoked:
                return "revoked"
            if not start <= now < end:
                return "expired"
            if seq is not None:
                return "replay"
            # Verify a permutation and adjacent inequalities independently of rank().
            if set(order) != set(range(15)):
                return "permutation"
            if any((scores[a], a) >= (scores[b], b) for a, b in zip(order, order[1:])):
                return "incorrect"
            db.execute("INSERT INTO receipts(digest,accepted) VALUES(?,?)", (digest, now))
        return "accepted"

    def credits(self, grant):
        with self._transaction() as (db, _):
            return db.execute("""SELECT count(*) FROM receipts JOIN jobs USING(digest)
                                 WHERE grant_id=?""", (grant,)).fetchone()[0]

    def observations(self, *, stop=True):
        """Offline projection only. Recheck revocation before exposing any receipt."""
        if stop is not False:
            return []
        with self._transaction() as (db, now):
            rows = db.execute("""SELECT seq,digest,seed,accepted FROM receipts
                JOIN jobs USING(digest) JOIN grants ON grants.id=jobs.grant_id
                WHERE revoked=0 AND grants.start<=? AND grants.expiry>? ORDER BY seq""",
                              (now, now)).fetchall()
            return [json.dumps(dict(
                version="nasuraya.unity.observation/1", module="Workspace",
                instance="nish-offline", stream="rank-v1", event_id=digest.hex(),
                sequence=seq - 1, clock="fixture", sampled_s=float(at),
                source_revision="nish-rank-v1", mode="offline_fixture",
                topic="rank_certificate_verified", binary_value=1,
                evidence_root="rank-v1-" + str(seed), uncertainty=None,
                falsifier="Any missing index, duplicate or out-of-order pair",
                invalidation_ref=None), sort_keys=True) for seq, digest, seed, at in rows]
