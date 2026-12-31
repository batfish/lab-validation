from collections.abc import Sequence

import attr

from ...common.utils import normalized_network, optional_int_converter


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AristaIpRoute:
    """Route representing one route in the 'show ip route' command."""

    network: str = attr.ib(converter=normalized_network)
    vrf: str
    protocol: str

    # Next hops
    next_hop_ip: str | None
    vni: int | None
    vtep_ip: str | None

    # Route attributes
    preference: int | None = attr.ib(converter=optional_int_converter)
    next_hop_int: str | None
    metric: int | None = attr.ib(converter=optional_int_converter)
    # The VRF of an inter-VRF route's next hop
    egress_vrf: str | None = None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AristaBgpRoute:
    vrf: str
    is_active: bool
    is_ecmp: bool
    is_ecmp_head: bool
    not_installed_reason: str | None
    network: str = attr.ib(converter=normalized_network)
    next_hop_ip: str | None
    metric: int | None = attr.ib(converter=optional_int_converter)
    local_preference: int | None = attr.ib(converter=optional_int_converter)
    as_path: Sequence[int | tuple[int, ...]]
    weight: int | None = attr.ib(converter=optional_int_converter)
    origin_protocol: str | None
    origin_type: str
    # The path's standard communities, route targets, and large communities, as
    # Batfish writes them. None when
    # 'show bgp ipv4 unicast detail vrf all | json' was not collected, or
    # cannot tell this path from another.
    communities: frozenset[str] | None = None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AristaEvpnRoute:
    vrf: str
    is_active: bool
    network: str = attr.ib(converter=normalized_network)
    next_hop_ip: str | None
    local_preference: int | None = attr.ib(converter=optional_int_converter)
    as_path: Sequence[int | tuple[int, ...]]
    as_path_type: str
    weight: int | None
    origin: str
    origin_protocol: str | None

    # Evpn attributes
    route_distinguisher: str
    # The NLRI's Ethernet tag ID (`eti`). EOS sets it to the VNI in a
    # vlan-aware-bundle, so a bundle's type 3 routes for different VNIs differ
    # only in it. None when the route key has none.
    ethernet_tag: int | None = None
    # The path's standard communities and route targets, as Batfish writes
    # them. None when 'show bgp evpn detail | json' was not collected, or
    # cannot tell this path from another.
    communities: frozenset[str] | None = None
    # The path's MED, which EOS prints only when the path has one.
    med: int | None = attr.ib(default=None, converter=optional_int_converter)
