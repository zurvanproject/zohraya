"""Local synthetic owner; real pinned SensoryRoutes, no body runtime."""
from copy import deepcopy
from hashlib import sha1
from math import exp, fsum
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08 import cognitive_workspace_v07
# The retained module uses a sibling absolute import. Bind its actual sibling
# during import only, instead of adding the runtime folder to global sys.path.
with patch.dict(sys.modules, cognitive_workspace_v07=cognitive_workspace_v07):
    from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08 import interoception_v07

from .contract import Envelope, assessment, reference_relation
from .sensory import SENSORY_REV, sensory_fixture_pair

SEEDS = (261219421, 261219557, 261219683)


def owner_fixture():
    joints = {f"{j}_{s}": 0. for j in ("hip", "knee", "ankle") for s in "LR"}
    body = NS(fuel_J=180000., reserve_J=0., free_water_L=1., heat_J=0., fatigue=joints)
    return NS(state=NS(time_s=0., feet_m={}, tail_angle_rad={}), body=NS(state=body),
              coupling=NS(gas=NS(usable_o2_L=2., co2_store_L=.22)))


def advance(route, owner, dt, o2):
    owner.state.time_s += dt
    owner.coupling.gas.usable_o2_L = o2
    route.observe({"t_s": owner.state.time_s, "ledger": {"dt_s": dt},
                   "motor": {"regional_hazard": dict(owner.body.state.fatigue, tail=0.)},
                   "contact": {"by_foot_N": {"L": 0., "R": 0.}},
                   "balance": {"capture_margin_m": 0.}}, owner)
    return route.view()


def project(view, episode="fixture-A", **kw):
    return sensory_fixture_pair(view, instance="fixture-owner", clock="elapsed:s",
                               episode=episode, **kw)


def experiment(seed):
    rng = Random(seed)
    owner = owner_fixture()
    route = interoception_v07.SensoryRoutes(owner)
    history, disagreements, proxies_high = [], 0, 0
    for n in range(1, 97):
        dt, o2 = rng.choice((.25, .5, 1.)), rng.choice((.25, 1.5, 2.))
        view = advance(route, owner, dt, o2)
        end = owner.state.time_s
        history.append((end-dt, end, (2.-o2)/2.))
        # Independent finite-history integral for the 1-second low-pass filter;
        # CO2 is fixed at its baseline throughout this fixture.
        expected = fsum(x*(exp(-(end-b)) - exp(-(end-a))) for a,b,x in history)
        a,b = (Envelope.read(e.wire()) for e in project(view, episode=str(seed)))
        if ((a.binary_value, b.binary_value) != (int(o2 < 1), int(expected > .5))
                or (a.sampled_s, b.sampled_s, a.sequence, b.sequence) != (end, end, n, n)
                or a.key == b.key or reference_relation(a,b) != "shared_or_replayed"
                or assessment(b, stop=True) != "halted"):
            raise AssertionError((seed, n))
        disagreements += a.binary_value != b.binary_value
        proxies_high += b.binary_value
    return disagreements, proxies_high


class SensoryRegression(unittest.TestCase):
    def test_source_pin(self):
        src = Path(interoception_v07.__file__).read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(sha1(f"blob {len(src)}\0".encode()+src).hexdigest(), SENSORY_REV)

    def test_episode_identity_and_invalidation(self):
        p = owner_fixture()
        v = advance(interoception_v07.SensoryRoutes(p), p, .25, .25)
        before = deepcopy(v)
        a,b = project(v, invalidation_ref="fixture:withdrawn")
        self.assertEqual(v, before)
        self.assertEqual((a.binary_value, b.binary_value), (1,0))
        self.assertNotEqual(a.topic, b.topic)
        for e in (a,b):
            self.assertIsNone(e.uncertainty)
            self.assertEqual(assessment(Envelope.read(e.wire()), stop=False), "invalidated")
            self.assertEqual(assessment(e, stop=None), "halted")
        c,_ = project(v, episode="fixture-B")
        self.assertNotEqual(a.key, c.key)
        self.assertEqual(reference_relation(a,c), "independence_unverified")
        self.assertEqual(project(v)[0].key, a.key)

    def test_reject_unobserved_or_malformed(self):
        p = owner_fixture()
        route = interoception_v07.SensoryRoutes(p)
        with self.assertRaises(ValueError):
            project(route.view())
        v = advance(route, p, .25, 1.5)
        for changes in ({"sampled_at_s": float("nan")}, {"owner_frame_count": True},
                        {"ascending_route_proxies": {"gas_stress": 2}},
                        {"raw": {"usable_o2_L": -1}}, {"biophysical_nerve_model": True}):
            with self.assertRaises(ValueError):
                project(dict(v, **changes))

    def test_three_seed_filter_controls(self):
        for seed in SEEDS:
            disagreements, high = experiment(seed)
            self.assertTrue(0 < disagreements < 96 and 0 < high < 96)
            print(f"seed={seed} frames=96 raw_proxy_disagreements={disagreements} proxy_high={high}")
