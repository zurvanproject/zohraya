"""One owner-approved rank-v1 exchange per mutually authenticated connection."""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import sqlite3
import ssl
from time import monotonic, time

from .bridge import REPLY, SAMPLES, SIG, TASK, rank, raw, unpack
from .seed import ACCEPT, INVITE, SeedBridge, review

LIMIT = 5.0


@dataclass(frozen=True)
class Peer:
    """Trusted local configuration only. Pin the TLS leaf to the application key."""
    cert_sha256: bytes
    public_key: bytes
    source: str
    api_cost: int

    def __post_init__(self):
        if any(type(x) is not bytes or len(x) != 32 for x in
               (self.cert_sha256, self.public_key)):
            raise ValueError("identity")
        if self.source not in ("owned", "volunteer"):
            raise ValueError("source")
        if type(self.api_cost) is not int or self.api_cost != 0:
            raise ValueError("cost")


def context(ca, cert, key, *, server):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=ca)
    ctx.load_cert_chain(cert, key)
    if server:
        ctx.num_tickets = 0
    return ctx


def _timeout(stream, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("exchange")
    stream.settimeout(remaining)


def _read(stream, size, deadline):
    buf = bytearray()
    while len(buf) < size:
        _timeout(stream, deadline)
        chunk = stream.recv(size - len(buf))
        if not chunk:
            raise EOFError("short frame")
        buf.extend(chunk)
    return bytes(buf)


def _send(stream, data, deadline):
    _timeout(stream, deadline)
    stream.sendall(data)


def _pin(stream, peer):
    if (stream.version() != "TLSv1.3" or stream.context.verify_mode != ssl.CERT_REQUIRED
            or sha256(stream.getpeercert(binary_form=True)).digest() != peer.cert_sha256):
        raise ValueError("unapproved TLS peer")


def candidates(bridge, sample, peers):
    """Match approved, unspent offers to the local, zero-fee directory. No I/O to peers."""
    if (not isinstance(bridge, SeedBridge) or type(sample) is not int
            or sample not in SAMPLES):
        raise ValueError("configuration")
    directory = {}
    pins = set()
    for peer in peers:
        if (not isinstance(peer, Peer) or peer.public_key in directory
                or peer.cert_sha256 in pins):
            raise ValueError("ambiguous directory")
        directory[peer.public_key] = peer
        pins.add(peer.cert_sha256)
    with bridge._transaction() as (db, now):
        rows = db.execute("""SELECT g.id, g.worker FROM grants g JOIN seed_offers s USING(id)
            WHERE s.sample=? AND g.revoked=0 AND g.start<=? AND g.expiry>?
              AND s.withdrawn=0 AND s.owner_signature IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM jobs WHERE grant_id=g.id)
            ORDER BY g.expiry, g.id""", (sample, now, now))
        return [(ticket, directory[key]) for ticket, key in rows if key in directory]


def _terms(bridge, ticket, peer):
    with bridge._transaction() as (db, now):
        row = db.execute("""SELECT s.sample FROM seed_offers s JOIN grants g USING(id)
            WHERE g.id=? AND g.worker=? AND g.revoked=0 AND g.start<=? AND g.expiry>?
              AND s.withdrawn=0 AND s.owner_signature IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM jobs WHERE grant_id=g.id)""",
                         (ticket, peer.public_key, now, now)).fetchone()
        if not row:
            raise ValueError("no eligible offer")
        return row[0]


def serve_once(sock, ctx, peer, bridge):
    """Controller accepts one pull on an already connected socket. No listener here."""
    if not isinstance(bridge, SeedBridge) or not isinstance(peer, Peer):
        raise ValueError("configuration")
    deadline = monotonic() + LIMIT
    _timeout(sock, deadline)
    with ctx.wrap_socket(sock, server_side=True) as stream:
        _pin(stream, peer)
        ticket = _read(stream, 16, deadline)
        sample = _terms(bridge, ticket, peer)
        task = bridge.issue(ticket, sample)  # checks again inside the write transaction
        _send(stream, task, deadline)
        reply = _read(stream, REPLY.size + SIG, deadline)
        digest, _ = unpack(reply, REPLY, b"NRS1")
        if digest != sha256(task).digest():
            raise ValueError("wrong job")
        return bridge.receive(reply)


def _consume(path, ticket):
    # A worker keeps its own one-use ledger, separate from the controller.
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS spent(ticket BLOB PRIMARY KEY)")
        if not db.execute("INSERT OR IGNORE INTO spent VALUES(?)", (ticket,)).rowcount:
            raise ValueError("already used")


def pull_once(sock, ctx, peer, *, hostname, coordinator, owner, worker,
              invitation, approval, ledger, clock=time):
    """Worker requests its own approved fixture. No commands, paths or model input."""
    if (not isinstance(peer, Peer) or peer.public_key != raw(coordinator)
            or not ctx.check_hostname or not hostname):
        raise ValueError("coordinator")
    terms = review(invitation, coordinator, owner, worker.public_key(), clock=clock)
    owner.verify(approval, ACCEPT + invitation)
    ticket = bytes.fromhex(terms["ticket"])
    deadline = monotonic() + LIMIT
    _timeout(sock, deadline)
    with ctx.wrap_socket(sock, server_hostname=hostname) as stream:
        _pin(stream, peer)
        _send(stream, ticket, deadline)
        task = _read(stream, TASK.size + SIG, deadline)
        coordinator.verify(task[-SIG:], task[:-SIG])
        _, grant, target, start, end, scores = unpack(task, TASK, b"NRQ1")
        issued = unpack(invitation, INVITE, b"NSI1")[4]
        if (grant != ticket or target != raw(worker.public_key())
                or scores != SAMPLES[terms["sample"]] or start < issued
                or end > terms["expires_at"]
                or not start <= int(clock()) < end <= start + terms["max_task_seconds"]):
            raise ValueError("outside signed terms")
        _consume(ledger, ticket)
        _send(stream, rank(task, coordinator, worker, clock=clock), deadline)
