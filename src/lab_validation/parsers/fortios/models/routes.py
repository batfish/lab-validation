import attr

from ...common.utils import normalized_network


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FortiosRoute:
    """One next hop of a route in 'get router info routing-table all'."""

    # The routing table's VRF number, e.g. "0". FortiosValidator renames it
    # to Batfish's <vdom>:<number>.
    vrf: str
    network: str = attr.ib(converter=normalized_network)
    # Batfish protocol name, e.g. "connected", "static", "bgp", "ospfE2".
    protocol: str
    # Connected routes print no administrative distance or metric.
    admin: int
    metric: int
    next_hop_ip: str | None
    next_hop_int: str | None
    # "is a summary, Null": a blackhole route.
    discard: bool = False


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FortiosBgpRoute:
    """One path in 'get router info bgp network'."""

    vrf: str
    network: str = attr.ib(converter=normalized_network)
    best: bool
    internal: bool
    next_hop_ip: str
    metric: int | None
    local_preference: int | None
    weight: int
    as_path: tuple[int, ...]
    # "i", "e", or "?"
    origin: str
