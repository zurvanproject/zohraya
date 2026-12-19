"""Project two binary predicates from an offline SensoryRoutes.view() snapshot."""
import json

from .contract import Envelope, VERSION, finite, label

SENSORY_REV = "0c303c8b3542b0e30eca03254b97aa6739824914"


def sensory_fixture_pair(view, *, instance, clock, episode, invalidation_ref=None):
    """Caller supplies an isolated fixture episode and its owner clock; no live input.

    Keep a conservative episode-wide evidence root: the low-pass filter also
    depends on earlier frames. sampled_s is the emission time for the proxy.
    The delayed channel has no explicit input timestamp in view(), so omit it.
    """
    if not all(label(s) for s in (instance, clock, episode)):
        raise ValueError("fixture instance, clock and episode required")
    n = view["owner_frame_count"]
    t = view["sampled_at_s"]
    if type(n) is not int or n < 1 or not finite(t) or t < 0:
        raise ValueError("sampled owner frame required")
    if view["biophysical_nerve_model"] is not False:
        raise ValueError("expected functional proxies")
    o2 = view["raw"]["usable_o2_L"]
    proxy = view["ascending_route_proxies"]["gas_stress"]
    if not finite(o2) or o2 < 0 or not finite(proxy) or not 0 <= proxy <= 1:
        raise ValueError("invalid fixture observation")
    root = json.dumps(["sensory-fixture", instance, clock, episode], ensure_ascii=False,
                      separators=(",", ":"))
    def report(route, topic, value, falsifier):
        return Envelope(VERSION, "Tadash/SensoryRoutes", instance, root, f"{n}:{route}",
                        n, clock, t, SENSORY_REV, "offline_fixture", topic, int(value),
                        root, None, falsifier, invalidation_ref)
    return (report("owner", "owner.usable_o2_L<1", o2 < 1,
                   "pinned owner fixture does not satisfy the recorded predicate"),
            report("ascending", "proxy.gas_stress>0.5", proxy > 0.5,
                   "filter history at emission does not satisfy the recorded predicate"))
