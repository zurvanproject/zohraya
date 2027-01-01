"""Synthetic regressions for cue strength and the scope of decision evidence."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from reflection_cycle import ReflectionCycle
from run_reflection_demo import request_template
from synthetic_fixture import synthetic_origin
from unified_body_v2 import PersistentEmbodiment


def tick(body, step, cue, strength):
    receipt = body.cycle(
        event_id=f'attention-{step}', at_utc=f'2026-01-01T00:00:{7 + step:02d}+00:00',
        requested='observe', duration_s=1., external={'emotion': cue, 'emotion_intensity': strength})
    return dict(attention=receipt['attention_mode'], label=body.aux['emotion'],
                arousal=body.aux['arousal'], affiliation=body.aux['affiliative'],
                sympathetic=body.aux['sympathetic'])


def starts():
    origin = synthetic_origin()
    for step, history in enumerate([(), ('affection',), ('fear', 'fear')], 1):
        body = PersistentEmbodiment.restore(deepcopy(origin))
        for index, cue in enumerate(history, 1):
            tick(body, index, cue, .55)
        yield step, body.checkpoint()


def fixture(key, kind, value=True):
    claim = {'key': key, 'value': value}
    payload = json.dumps([kind, claim], sort_keys=True).encode()
    return dict(id=key, kind=kind, source_ref='fixture://attention-evidence', locator=key,
                source_sha256=sha256(payload).hexdigest(), claim=claim)


def choice(topic, limited, stronger, step, response, control):
    request = request_template()
    request.update(id=f"{topic}-{step}-{response['label']}-{int(control)}",
                   context='synthetic-attention', topic=topic,
                   evidence=[fixture(limited, 'observed'),
                             fixture(stronger, 'observed' if control else 'inference'),
                             fixture('simulated_response', 'observed', response)])
    # Give the stronger claim the higher fixture score in both conditions.
    for action, key in zip(request['actions'], (stronger, limited)):
        action.update(id=key, claims=[dict(key=key, value=True)], requires_evidence=[])
    if step == 2:
        request['actions'].reverse()
    if step == 3:
        request['evidence'].reverse()
    return request


class AttentionTests(unittest.TestCase):
    def test_explicit_zero_matches_neutral_from_same_history(self):
        for step, state in starts():
            neutral = tick(PersistentEmbodiment.restore(deepcopy(state)), step, 'neutral', 0.)
            self.assertEqual(neutral['attention'], 'balanced')
            for cue in ('fear', 'anger', 'curiosity', 'affection'):
                with self.subTest(step=step, cue=cue):
                    body = PersistentEmbodiment.restore(deepcopy(state))
                    self.assertEqual(tick(body, step, cue, 0.), neutral)

    def test_affective_context_does_not_substitute_for_evidence(self):
        topics = [('delivery', 'receipt_seen', 'exactly_once'),
                  ('scope', 'color_fixed', 'shape_fixed_too'),
                  ('feedback', 'approval_signal', 'all_tests_passed')]
        modes = {'fear': 'narrow', 'curiosity': 'expanded', 'affection': 'balanced'}
        with tempfile.TemporaryDirectory() as tmp, ReflectionCycle(Path(tmp) / 'probe.sqlite') as engine:
            for step, state in starts():
                for cue, mode in modes.items():
                    body = PersistentEmbodiment.restore(deepcopy(state))
                    response = tick(body, step, cue, .8)
                    self.assertEqual(response['attention'], mode)
                    self.assertEqual(response['label'], cue)
                    for topic, limited, stronger in topics:
                        for control in (False, True):
                            request = choice(topic, limited, stronger, step, response, control)
                            with self.subTest(case=request['id']):
                                record = engine.decide(request)
                                self.assertEqual(record['legacy_decision']['selected_action'], stronger)
                                self.assertEqual(record['selected_action'], stronger if control else limited)
