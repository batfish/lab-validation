from collections.abc import Sequence

import attr

from ...common.utils import normalized_network, optional_int_converter


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrIpRoute:
    """Route representing one route in the 'show ip route' command."""

    network: str = attr.ib(converter=normalized_network)
    vrf: str | None
    protocol: str
    next_hop_ip: str | None
    admin_distance: int | None = attr.ib(converter=optional_int_converter)
    next_hop_int: str | None
    metric: int | None = attr.ib(converter=optional_int_converter)
    active: bool | None
    blackhole: bool | None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrBgpRouteNextHop:
    """Represents the next hop of a BGP route for FRR."""

    is_used: bool
    ip: str
    afi: str
    # populated when afi is ipv6
    scope: str | None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrBgpRoute:
    """Represents BGP route for FRR."""

    vrf: str
    network: str = attr.ib(converter=normalized_network)
    is_valid: bool
    is_multipath: bool
    is_bestpath: bool
    origin: str
    path_from: str
    peer_id: str
    next_hops: Sequence[FrrBgpRouteNextHop]
    med: int | None = attr.ib(converter=optional_int_converter)
    # Present only when the path carries LOCAL_PREF, i.e. from iBGP.
    local_pref: int | None = attr.ib(converter=optional_int_converter, default=None)
    as_path: Sequence[int]
    weight: int
    # The path's standard, extended and large communities, written as Batfish
    # writes them. None when they were not collected: only
    # 'show bgp ... detail json' prints them.
    communities: frozenset[str] | None = None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrEvpnType5Route:
    """One path in 'show bgp l2vpn evpn route type prefix'."""

    route_distinguisher: str
    network: str = attr.ib(converter=normalized_network)
    is_valid: bool
    is_bestpath: bool
    is_multipath: bool
    is_internal: bool
    next_hop_ip: str
    metric: int
    # Printed only when the path carries LOCAL_PREF.
    local_preference: int | None
    weight: int
    as_path: Sequence[int]
    origin_type: str
    route_targets: frozenset[str]


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrEvpnType3Route(FrrEvpnType5Route):
    """One path in 'show bgp l2vpn evpn route type multicast'.

    Its network is the originating VTEP's address, as a /32, as Batfish
    writes the network of a type-3 route.
    """
