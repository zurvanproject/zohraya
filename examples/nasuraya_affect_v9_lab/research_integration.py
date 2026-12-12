"""Synthetic, report-only boundary between V9 and the pinned atlas.
No runtime imports, network, real consent inference, execution, or private memory.
The caller supplies simulated frames and explicit test gates, never a live sensor.
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
from pleasure_engine import Engine
from baseline_v3 import Frame, SCALARS
from semantic_index import BLOB, COMMIT, connect, get, related

SCHEMA = 'zohraya.affect_workspace.synthetic.v1'
RELATIONS = {'R016': ('Z10', 'Z06'), 'R032': ('Z20', 'Z19'),
             'R039': ('Z22', 'Z21'), 'R040': ('Z10', 'Z22')}
CONCEPTS = ('Z06','Z10','Z13','Z18','Z19','Z20','Z21','Z22')
CONFLICTS = ('C04','C08','C10','C11')


def documentary_context(db_path):
    p = Path(db_path).resolve(strict=True)
    before = hashlib.sha256(p.read_bytes()).hexdigest()
    db = connect(p)
    try:
        db.execute('PRAGMA query_only=ON')
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('invalid atlas database')
        docs = {i: get(db, i)['record'] for i in (*CONCEPTS, *CONFLICTS, *RELATIONS)}
        for i, pair in RELATIONS.items():
            r = docs[i]
            if (r['from'], r['to']) != pair:
                raise ValueError('relation direction changed')
            for endpoint in pair:
                matches = [e for e in related(db, endpoint, 'relation') if e['id'] == i]
                if len(matches) != 1 or (matches[0]['src'], matches[0]['dst']) != pair:
                    raise ValueError('relation lookup inconsistent')
        if docs['R032']['status'] != 'proposed_mapping':
            raise ValueError('R032 must remain proposed')
        candidate = [e for e in related(db, 'T08', 'scenario_conflict', 'out') if e['dst']=='C11']
        if len(candidate)!=1 or candidate[0]['record']['status']!='candidate_unreviewed':
            raise ValueError('T08 candidate provenance missing')
    finally:
        db.close()
    if before != hashlib.sha256(p.read_bytes()).hexdigest():
        raise ValueError('atlas modified during read')
    return dict(blob=BLOB, commit=COMMIT, db_sha256=before, scope='documentary_only',
                records=docs, t08_candidate=candidate[0]['record'])


class LabWorkspace:
    """Explicit adapter, not an installed agent or a real JiuwenMemory client."""
    def __init__(self, engine, atlas_db):
        if not isinstance(engine, Engine):
            raise TypeError('V9 synthetic engine required')
        self.engine = engine
        self._docs = documentary_context(atlas_db)

    def tick(self, frame, refs=(), *, episode, end=False, group=None):
        if not isinstance(frame, Frame):
            raise TypeError('synthetic Frame required')
        result = self.engine.tick(frame, refs, episode=episode, end=end, group=group)
        if result['action_authorized'] or result['subjective_claim']:
            raise RuntimeError('invalid synthetic boundary')
        # Never publish raw signals, ratings, reference values, or the event ledger.
        closed = frame.stop or not frame.authorized
        stable = result['stable_preference']
        packet = dict(schema=SCHEMA, scope='synthetic_diagnostic_only',
                      event_id=result['event_id'], revision=result['revision'], episode_id=episode,
                      sensor_status=result['reference_status'], accepted=result['accepted'],
                      gate='closed' if closed else 'synthetic_input_only',
                      computed_state=None if closed else {k:result[k] for k in SCALARS},
                      preference=None if closed else {k:stable[k] for k in ('estimate','uncertainty_index','mode')},
                      episode_status=result['episode_status'],
                      atlas={'blob':self._docs['blob'],'commit':self._docs['commit'],
                             'relation_ids':list(RELATIONS), 'conflict_ids':list(CONFLICTS),
                             'scope':'documentary_only'},
                      evidence={'independence_authenticated':False,'runtime_connected':False,
                                'subjective_claim':False,'action_authorized':False})
        # Reference missing/provisional is not proof of preference validity.
        if result['reference_status'] != 'verified_quorum':
            packet['preference'] = None
        return deepcopy(packet)

    def checkpoint(self):
        return {'schema':SCHEMA,'atlas_blob':self._docs['blob'],'engine':self.engine.checkpoint()}

    @classmethod
    def restore(cls, checkpoint, atlas_db):
        if set(checkpoint)!={'schema','atlas_blob','engine'} or checkpoint['schema']!=SCHEMA or checkpoint['atlas_blob']!=BLOB:
            raise ValueError('workspace checkpoint mismatch')
        return cls(Engine.restore(checkpoint['engine']), atlas_db)

    def correct(self, event_id, signals, refs=()):
        receipt = self.engine.correct(event_id, signals, refs)
        return dict(receipt, scope='synthetic_replay_only', action_authorized=False)
