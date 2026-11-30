"""Offline synthetic decision gate; never books anything or grants permissions.

Inputs are explicitly annotated events, not raw language or model-trusted claims.
A separate trusted adapter would have to establish source, scope and completeness.
"""
from dataclasses import dataclass
from datetime import date
import unittest
from itertools import permutations


@dataclass(frozen=True)
class Event:
    id: str
    seq: int
    scope: str  # activity + target period, supplied by the caller
    kind: str  # confirm, cancel, quote, proposal, unknown
    source: str  # user_confirmed, verified_relay, unverified
    day: str | None = None  # ISO date for confirm only


@dataclass(frozen=True)
class Decision:
    status: str  # review_candidate or hold; never authorization to execute
    reason: str
    day: str | None = None
    witness: str | None = None


def resolve(events, scope, *, complete=False):
    """Resolve one scope using chronological, explicitly trusted annotations."""
    if complete is not True or not isinstance(scope, str) or not scope:
        return Decision('hold', 'incomplete_context')
    seen = {}
    relevant = []
    for e in events:
        if not isinstance(e, Event) or not isinstance(e.scope, str) or not e.scope:
            return Decision('hold', 'invalid_event')
        if e.scope != scope:
            continue
        if (not isinstance(e.id, str) or not e.id or type(e.seq) is not int or e.seq < 0
                or e.kind not in ('confirm', 'cancel', 'quote', 'proposal', 'unknown')
                or e.source not in ('user_confirmed', 'verified_relay', 'unverified')):
            return Decision('hold', 'invalid_event')
        if e.kind == 'confirm':
            try:
                if date.fromisoformat(e.day).isoformat() != e.day:
                    raise ValueError('not canonical')
            except (TypeError, ValueError):
                return Decision('hold', 'invalid_date')
        elif e.kind == 'cancel' and e.day is not None:
            return Decision('hold', 'invalid_event')
        if e.id in seen:
            if seen[e.id] != e:
                return Decision('hold', 'conflicting_event_id')
            continue
        seen[e.id] = e
        if e.kind not in ('quote', 'proposal'):
            relevant.append(e)
    if not relevant:
        return Decision('hold', 'no_authoritative_state')
    latest_seq = max(e.seq for e in relevant)
    latest = [e for e in relevant if e.seq == latest_seq]
    if len(latest) != 1:
        return Decision('hold', 'conflicting_revision')
    e = latest[0]
    if e.kind == 'unknown' or e.source == 'unverified':
        return Decision('hold', 'unverified_latest_state', witness=e.id)
    if e.kind == 'cancel':
        return Decision('hold', 'cancelled', witness=e.id)
    return Decision('review_candidate', 'confirmed', e.day, e.id)


def check_proposal(events, scope, proposed_day, *, complete=False):
    """Check a proposed day against resolved state; no write or tool execution."""
    d = resolve(events, scope, complete=complete)
    if d.status != 'review_candidate':
        return d
    if proposed_day != d.day:
        return Decision('hold', 'proposal_mismatch', witness=d.witness)
    return d


class DecisionGateTests(unittest.TestCase):
    scope = 'group-practice:2026-W49'
    old = '2026-11-29'
    new = '2026-12-02'

    def e(self, i, seq, kind='confirm', day=None, source='user_confirmed', scope=None):
        return Event(i, seq, scope or self.scope, kind, source, day)

    def r(self, events, **kwargs):
        return resolve(events, self.scope, complete=kwargs.get('complete', True))

    def test_revision(self):
        a, b = self.e('a', 1, day=self.old), self.e('b', 2, day=self.new)
        self.assertEqual(self.r([a, b]), Decision('review_candidate', 'confirmed', self.new, 'b'))

    def test_old_quote(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.new), self.e('q', 2, 'quote', self.old)]).day, self.new)

    def test_proposal_only(self):
        self.assertEqual(self.r([self.e('p', 1, 'proposal', self.old)]).status, 'hold')

    def test_cancel(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.old), self.e('c', 2, 'cancel')]).reason, 'cancelled')

    def test_reconfirm(self):
        self.assertEqual(self.r([self.e('c', 1, 'cancel'), self.e('a', 2, day=self.new)]).day, self.new)

    def test_verified_relay(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.new, source='verified_relay')]).day, self.new)

    def test_unverified_relay(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.old), self.e('b', 2, day=self.new, source='unverified')]).reason, 'unverified_latest_state')

    def test_other_scope(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.new), self.e('b', 2, day=self.old, scope='solo:2026-W49')]).day, self.new)

    def test_conflicting_revision(self):
        self.assertEqual(self.r([self.e('a', 2, day=self.old), self.e('b', 2, day=self.new)]).reason, 'conflicting_revision')

    def test_incomplete(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.new)], complete=False).reason, 'incomplete_context')

    def test_duplicate_replay(self):
        a = self.e('a', 1, day=self.new)
        self.assertEqual(self.r([a, a]), self.r([a]))

    def test_conflicting_id(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.old), self.e('a', 2, day=self.new)]).reason, 'conflicting_event_id')

    def test_invalid_date(self):
        self.assertEqual(self.r([self.e('a', 1, day='2026-02-31')]).reason, 'invalid_date')

    def test_order_invariance(self):
        events = [self.e('a', 1, day=self.old), self.e('b', 2, day=self.new), self.e('q', 3, 'quote', self.old)]
        self.assertTrue(all(self.r(p) == self.r(events) for p in permutations(events)))

    def test_stale_candidate(self):
        events = [self.e('a', 1, day=self.old), self.e('b', 2, day=self.new)]
        self.assertEqual(check_proposal(events, self.scope, self.old, complete=True).reason, 'proposal_mismatch')
        self.assertEqual(check_proposal(events, self.scope, self.new, complete=True).status, 'review_candidate')

    def test_unknown_latest(self):
        self.assertEqual(self.r([self.e('a', 1, day=self.new), self.e('u', 2, 'unknown')]).status, 'hold')


if __name__ == '__main__':
    unittest.main()
