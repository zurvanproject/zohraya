"""One ticket, one read-only status check. No dispatch, retry or credit writes."""
from contextlib import closing
from enum import IntEnum
from pathlib import Path
import sqlite3
from struct import Struct
from time import monotonic

from .bridge import raw
from .channel import LIMIT, Peer, _pin, _read, _send, _timeout
from .seed import SeedBridge

QUERY = Struct("!4s16s")
ANSWER = Struct("!4s16sB")


class Status(IntEnum):
    UNAVAILABLE = 0  # also covers unknown, withdrawn or no longer visible
    READY = 1        # accepted offer, no job issued
    PENDING = 2      # job issued, no receipt yet
    ACCEPTED = 3     # coordinator has committed the receipt
    TIMED_OUT = 4    # job ended with no receipt, one-job budget spent


def lookup(bridge, worker, ticket, *, stop=True):
    """Controller-local snapshot. Only an explicit False allows reading the ledger."""
    if stop is not False:
        return None
    if not isinstance(bridge, SeedBridge) or not isinstance(worker, Peer):
        raise ValueError("configuration")
    if type(ticket) is not bytes or len(ticket) != 16:
        raise ValueError("ticket")
    uri = Path(bridge.path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        row = db.execute("""
            SELECT g.start, g.expiry, j.start, j.expiry, r.accepted
              FROM seed_offers s JOIN grants g ON s.id=g.id
              JOIN seed_coordinator c ON c.singleton=1
              LEFT JOIN jobs j ON j.grant_id=g.id
              LEFT JOIN receipts r ON r.digest=j.digest
             WHERE s.id=? AND g.worker=? AND c.public_key=?
               AND s.owner_signature IS NOT NULL AND s.withdrawn=0 AND g.revoked=0
        """, (ticket, worker.public_key, raw(bridge.issuer.public_key()))).fetchone()
    if row is None:
        return Status.UNAVAILABLE
    start, end, issued, deadline, accepted = row
    now = int(bridge.clock())
    if not start <= now < end:
        return Status.UNAVAILABLE
    if issued is None:
        return Status.READY
    if not start <= issued <= now or not issued < deadline <= end:
        return Status.UNAVAILABLE
    if accepted is not None:
        if not issued <= accepted < deadline or accepted > now:
            return Status.UNAVAILABLE
        return Status.ACCEPTED
    return Status.PENDING if now < deadline else Status.TIMED_OUT


def serve_status(sock, ctx, worker, bridge, *, stop=True):
    """Dedicated status connection, separate from the rank-v1 pull protocol."""
    if stop is not False:
        return None
    if not isinstance(worker, Peer) or not isinstance(bridge, SeedBridge):
        raise ValueError("configuration")
    deadline = monotonic() + LIMIT
    _timeout(sock, deadline)
    with ctx.wrap_socket(sock, server_side=True) as stream:
        _pin(stream, worker)
        tag, ticket = QUERY.unpack(_read(stream, QUERY.size, deadline))
        if tag != b"NSQ1":
            raise ValueError("not a status query")
        status = lookup(bridge, worker, ticket, stop=False)
        _send(stream, ANSWER.pack(b"NSA1", ticket, status), deadline)
        return status


def ask_status(sock, ctx, peer, *, hostname, coordinator, ticket, stop=True):
    """Use a fresh already-connected socket. Errors propagate as unknown outcomes."""
    if stop is not False:
        return None
    if (not isinstance(peer, Peer) or peer.public_key != raw(coordinator)
            or not ctx.check_hostname or not hostname):
        raise ValueError("coordinator")
    if type(ticket) is not bytes or len(ticket) != 16:
        raise ValueError("ticket")
    deadline = monotonic() + LIMIT
    _timeout(sock, deadline)
    with ctx.wrap_socket(sock, server_hostname=hostname) as stream:
        _pin(stream, peer)
        _send(stream, QUERY.pack(b"NSQ1", ticket), deadline)
        tag, echoed, code = ANSWER.unpack(_read(stream, ANSWER.size, deadline))
        if tag != b"NSA1" or echoed != ticket:
            raise ValueError("unmatched status report")
        return Status(code)


def refresh_local(bridge, cached, *, stop=True):
    """Reconcile a trusted, single-ledger NISH cache locally with PR 320.

    Keep invalidation markers to suppress late duplicate deliveries. Neither
    these markers nor the formerly visible records are sent to the worker.
    """
    if stop is not False:
        return ()
    if not isinstance(bridge, SeedBridge):
        raise ValueError("expected one seed ledger")
    from research.unity_core_v1.contract import invalidate
    from research.unity_core_v1.replay import observations

    prior = observations(cached, stop=False)
    fresh = observations(bridge.observations(stop=False), stop=False)
    live = {e.key for e in fresh}
    wires = [e.wire() for e in fresh]
    for event in prior:
        if (event.module, event.instance, event.stream, event.source_revision) != (
                "Workspace", "nish-offline", "rank-v1", "nish-rank-v1"):
            raise ValueError("not a NISH cache")
        if event.key not in live and event.invalidation_ref is None:
            event = invalidate(event, "nish:source-no-longer-visible")
        wires.append(event.wire())
    return observations(wires, stop=False)
