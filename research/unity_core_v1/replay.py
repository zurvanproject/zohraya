"""Reduce a finite offline delivery batch; clocks from different streams stay separate."""
from dataclasses import replace
from .contract import Envelope


def observations(wires, *, stop=True):
    """Return canonical observations. A stop prevents even consuming the batch."""
    if stop is not False:
        return ()
    seen = {}
    for wire in wires:
        event = Envelope.read(wire)
        old = seen.get(event.key)
        if old is not None:
            if replace(old, invalidation_ref=None) != replace(event, invalidation_ref=None):
                raise ValueError("conflicting observation for one key")
            if old.invalidation_ref and event.invalidation_ref not in (None, old.invalidation_ref):
                raise ValueError("conflicting invalidation")
            if old.invalidation_ref:
                continue
        seen[event.key] = event
    return tuple(seen[k] for k in sorted(seen))
