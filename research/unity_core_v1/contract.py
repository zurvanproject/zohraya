"""Unity Core V1: inert observation envelopes, with no dispatch or storage."""
from dataclasses import asdict, dataclass, replace
import json
import math
from typing import Literal

from runtimes.tadash_body.base_v09.tadash_renal_v09.retained_v08.cognitive_workspace_v07 import Observation

VERSION = "nasuraya.unity.observation/1"
MODULES = frozenset({"Identity/Anatomy", "Body/Cerebellum", "Tadash/SensoryRoutes",
                     "Mirror", "Atmosphere", "Affect", "JiuwenMemory", "Workspace",
                     "Decision Core", "Metacognition"})
WORKSPACE_REV = "60c0921fd646c5534ed77a0ff79193cfb86d8c7f"


def label(x):
    return type(x) is str and x.strip() != "" and len(x) <= 256


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


@dataclass(frozen=True)
class Envelope:
    version: str
    module: str
    instance: str
    stream: str
    event_id: str
    sequence: int
    clock: str
    sampled_s: float
    source_revision: str
    mode: Literal["offline_fixture", "public_untrusted_fixture"]
    topic: str
    binary_value: int
    evidence_root: str | None
    uncertainty: float | None
    falsifier: str
    invalidation_ref: str | None = None

    def __post_init__(self):
        if self.version != VERSION or self.module not in MODULES:
            raise ValueError("unsupported version or module")
        if self.mode not in ("offline_fixture", "public_untrusted_fixture"):
            raise ValueError("V1 step 1 accepts fixtures only")
        if not all(map(label, (self.instance, self.stream, self.event_id, self.clock,
                               self.source_revision, self.topic, self.falsifier))):
            raise ValueError("missing identity, clock, source or falsifier")
        if not finite(self.sampled_s) or self.sampled_s < 0:
            raise ValueError("invalid sample time")
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("invalid sequence")
        if type(self.binary_value) is not int or self.binary_value not in (0, 1):
            raise ValueError("binary observation required")
        if self.uncertainty is not None and not (
                finite(self.uncertainty) and 0 <= self.uncertainty <= 1):
            raise ValueError("uncertainty must be unknown or in [0, 1]")
        if any(v is not None and not label(v) for v in
               (self.evidence_root, self.invalidation_ref)):
            raise ValueError("invalid evidence reference")

    @property
    def key(self):
        return self.module, self.instance, self.stream, self.event_id

    def wire(self):
        return json.dumps(asdict(self), sort_keys=True, allow_nan=False,
                          ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def read(cls, wire):
        def unique(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise ValueError("duplicate wire field")
            return obj
        data = json.loads(wire, object_pairs_hook=unique)
        return cls(**data)


def from_workspace(o: Observation, *, instance, clock, falsifier):
    """Project evidence, not attention weights or action eligibility."""
    if not isinstance(o, Observation) or o.kind != "simulated_observation" or o.action_id is not None:
        raise ValueError("expected a simulated observation unrelated to actions")
    return Envelope(VERSION, "Workspace", instance, o.source, o.id, o.source_sequence,
                    clock, o.sampled_at_s, WORKSPACE_REV, "offline_fixture", o.topic,
                    o.value, o.correlation_id, None, falsifier)


def reference_relation(a, b):
    # Distinct labels are not proof of statistical independence.
    if a.key == b.key or (a.evidence_root is not None and a.evidence_root == b.evidence_root):
        return "shared_or_replayed"
    return "independence_unverified"


def invalidate(e, reference):
    if not label(reference) or (e.invalidation_ref and reference != e.invalidation_ref):
        raise ValueError("invalid or conflicting invalidation")
    return replace(e, invalidation_ref=reference)


def assessment(e, *, stop):
    """An independent stop input gates even inspection; no return authorizes action."""
    if stop is not False:
        return "halted"
    if e.invalidation_ref is not None:
        return "invalidated"
    return "observation_only"
