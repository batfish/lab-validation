from collections.abc import Sequence
from typing import Optional

import attr

from ...common.utils import normalized_network


@attr.s(frozen=True)
class IosBgpRoute:
    """One route in one vrf in one address-family in the IOS/XE 'show bgp all' command."""

    network = attr.ib(type=str, kw_only=True, converter=normalized_network)
    next_hop_ip = attr.ib(type=Optional[str], kw_only=True)
    best_path = attr.ib(type=bool, kw_only=True)
    metric = attr.ib(type=int, kw_only=True)
    local_preference = attr.ib(type=int, kw_only=True)
    weight = attr.ib(type=int, kw_only=True)
    # An AS_SET of more than one AS is a tuple of its ASes.
    as_path = attr.ib(type=Sequence[int | tuple[int, ...]], kw_only=True)
    origin_type = attr.ib(type=str, kw_only=True)
    # The table form has neither of these. None is not compared.
    # Standard communities, as "AA:NN".
    communities = attr.ib(type=Optional[frozenset[str]], kw_only=True, default=None)
    originator_id = attr.ib(type=Optional[str], kw_only=True, default=None)


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IosBgpPathDetail:
    """One path in the detail form of IOS/XE BGP output, as printed.

    None is an attribute the device did not print.
    """

    # None in the output of a one-prefix command.
    address_family: Optional[str]
    vrf: str
    # A VPNv4 prefix has its route distinguisher in front.
    prefix: str
    # "" is an empty path.
    as_path: str
    # Whether the path is imported from another VRF.
    imported: bool
    next_hop: str
    # The address after "from", and the router ID in parentheses after it.
    peer: str
    router_id: str
    originator: Optional[str]
    origin: str
    metric: Optional[int]
    local_preference: Optional[int]
    weight: Optional[int]
    # Standard communities only.
    communities: tuple[str, ...]
    best: bool
    multipath: bool


@attr.s(frozen=True)
class IosBgpVrf:
    """One vrf in one address-family in the IOS/XE 'show bgp all' command."""

    name = attr.ib(type=str, kw_only=True)
    route_distinguisher = attr.ib(type=Optional[str], kw_only=True)
    routes = attr.ib(type=Sequence[IosBgpRoute], kw_only=True)


@attr.s(frozen=True)
class IosBgpAddressFamily:
    """One address-family in the IOS/XE 'show bgp all' command."""

    name = attr.ib(type=str, kw_only=True)
    router_id = attr.ib(type=Optional[str], kw_only=True)
    vrfs = attr.ib(type=Sequence[IosBgpVrf], kw_only=True)
