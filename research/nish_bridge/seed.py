"""Owner-initiated offline admission for the NISH rank fixture."""
from secrets import token_bytes
from struct import Struct
from time import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .bridge import Bridge, SAMPLES, SIG, TTL, raw, signed, unpack

# NSI1 means one synthetic rank job, one test credit on verified completion.
INVITE = Struct("!4s16s32s32s32sQQH")
ACCEPT = b"NISH/accept-one-rank/v1\0"
CANCEL = b"NISH/withdraw/v1\0"


def review(invitation, coordinator, owner, worker, *, clock=time):
    """Owner side. Check against independently held keys before presenting terms."""
    ticket, issuer, signer, target, start, end, sample = unpack(invitation, INVITE, b"NSI1")
    coordinator.verify(invitation[-SIG:], invitation[:-SIG])
    if (issuer, signer, target) != (raw(coordinator), raw(owner), raw(worker)):
        raise ValueError("identity")
    if len({issuer, signer, target}) != 3 or sample not in SAMPLES:
        raise ValueError("scope")
    if not start <= int(clock()) < end <= start + 3600:
        raise ValueError("deadline")
    return dict(ticket=ticket.hex(), task="rank-v1", sample=sample, jobs=1,
                expires_at=end, max_task_seconds=TTL, test_credit_if_verified=1)


def consent(invitation, coordinator, owner_private, worker, *, agree, clock=time):
    review(invitation, coordinator, owner_private.public_key(), worker, clock=clock)
    if agree is not True:
        raise ValueError("explicit consent required")
    return owner_private.sign(ACCEPT + invitation)


class SeedBridge(Bridge):
    """Use a dedicated local ledger. Owner/worker bindings are verified out of band."""

    def __init__(self, path, issuer, *, clock=time):
        super().__init__(path, issuer, clock=clock)
        with self._transaction() as (db, _):
            db.execute("""CREATE TABLE IF NOT EXISTS seed_coordinator(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), public_key BLOB NOT NULL)""")
            key = raw(issuer.public_key())
            db.execute("INSERT OR IGNORE INTO seed_coordinator VALUES(1,?)", (key,))
            if db.execute("SELECT public_key FROM seed_coordinator").fetchone() != (key,):
                raise ValueError("coordinator mismatch")
            db.execute("""CREATE TABLE IF NOT EXISTS seed_offers(
                id BLOB PRIMARY KEY, invitation BLOB UNIQUE NOT NULL,
                sample INTEGER NOT NULL, owner_signature BLOB,
                withdrawn INTEGER NOT NULL DEFAULT 0)""")
            # Enforce the one-job budget even on concurrent or legacy job insertion.
            db.execute("""CREATE TRIGGER IF NOT EXISTS seed_budget
                BEFORE INSERT ON jobs
                WHEN EXISTS (SELECT 1 FROM seed_offers WHERE id=NEW.grant_id)
                BEGIN
                  SELECT RAISE(ABORT, 'seed budget') WHERE
                    EXISTS (SELECT 1 FROM jobs WHERE grant_id=NEW.grant_id)
                    OR NOT EXISTS (SELECT 1 FROM seed_offers WHERE id=NEW.grant_id
                      AND sample=NEW.seed AND withdrawn=0 AND owner_signature IS NOT NULL);
                END""")

    def enroll(self, *args, **kwargs):
        raise ValueError("use signed seed acceptance")

    def invite(self, owner, worker, sample, *, requested, seconds):
        """Local operator only, after checking the owner's request and key binding."""
        if requested is not True or type(seconds) is not int or not 1 <= seconds <= 3600:
            raise ValueError("request")
        if type(sample) is not int or sample not in SAMPLES:
            raise ValueError("sample")
        if not all(isinstance(k, Ed25519PublicKey) for k in (owner, worker)):
            raise ValueError("key")
        keys = (raw(self.issuer.public_key()), raw(owner), raw(worker))
        if len(set(keys)) != 3:
            raise ValueError("distinct keys required")
        ticket = token_bytes(16)
        with self._transaction() as (db, now):
            invitation = signed(INVITE.pack(b"NSI1", ticket, *keys, now, now+seconds,
                                            sample), self.issuer)
            db.execute("INSERT INTO seed_offers(id,invitation,sample) VALUES(?,?,?)",
                       (ticket, invitation, sample))
        return invitation

    def _verify(self, invitation, signature, purpose):
        ticket, issuer, owner, worker, start, end, sample = unpack(invitation, INVITE, b"NSI1")
        if issuer != raw(self.issuer.public_key()) or sample not in SAMPLES:
            raise ValueError("scope")
        self.issuer.public_key().verify(invitation[-SIG:], invitation[:-SIG])
        if type(signature) is not bytes or len(signature) != SIG:
            raise ValueError("signature size")
        Ed25519PublicKey.from_public_bytes(owner).verify(signature, purpose + invitation)
        return ticket, worker, start, end

    def accept(self, invitation, signature):
        ticket, worker, start, end = self._verify(invitation, signature, ACCEPT)
        with self._transaction() as (db, now):
            if not start <= now < end <= start + 3600:
                raise ValueError("deadline")
            changed = db.execute("""UPDATE seed_offers SET owner_signature=?
                WHERE invitation=? AND withdrawn=0 AND owner_signature IS NULL""",
                                 (signature, invitation)).rowcount
            if changed != 1:
                raise ValueError("unavailable")
            db.execute("UPDATE grants SET revoked=1 WHERE expiry<=?", (now,))
            if db.execute("SELECT 1 FROM grants WHERE worker=? AND revoked=0",
                          (worker,)).fetchone():
                raise ValueError("already enrolled")
            db.execute("INSERT INTO grants(id,worker,start,expiry) VALUES(?,?,?,?)",
                       (ticket, worker, now, end))
        return ticket

    def available(self, sample):
        """Only unused, accepted offers are discoverable. Return local tickets only."""
        if type(sample) is not int or sample not in SAMPLES:
            raise ValueError("sample")
        with self._transaction() as (db, now):
            rows = db.execute("""SELECT g.id FROM grants g JOIN seed_offers s USING(id)
                WHERE s.sample=? AND s.withdrawn=0 AND s.owner_signature IS NOT NULL
                  AND g.revoked=0 AND g.start<=? AND g.expiry>?
                  AND NOT EXISTS (SELECT 1 FROM jobs WHERE grant_id=g.id)
                ORDER BY g.expiry, g.id""", (sample, now, now))
            return [row[0] for row in rows]

    def withdraw(self, invitation, signature):
        ticket, *_ = self._verify(invitation, signature, CANCEL)
        self.revoke(ticket)

    def revoke(self, grant):
        with self._transaction() as (db, _):
            db.execute("UPDATE seed_offers SET withdrawn=1 WHERE id=?", (grant,))
            db.execute("UPDATE grants SET revoked=1 WHERE id=?", (grant,))

    def _check_scope(self, db, grant, seed):
        if not db.execute("""SELECT 1 FROM seed_offers WHERE id=? AND sample=?
            AND owner_signature IS NOT NULL AND withdrawn=0
            AND NOT EXISTS (SELECT 1 FROM jobs WHERE grant_id=?)""",
                          (grant, seed, grant)).fetchone():
            raise ValueError("scope or budget")
