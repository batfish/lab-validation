from collections.abc import Sequence

import attr

from ...common.utils import normalized_network, optional_int_converter


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosMainRibRoute:
    # Route key
    network: str = attr.ib(converter=normalized_network)
    vrf: str
    protocol: str
    next_hop_ip: str | None

    # Route attributes
    active: bool
    admin: int = attr.ib(converter=int)
    next_hop_int: str | None
    metric: int | None = attr.ib(converter=optional_int_converter)
    nh_type: str | None
    tag: int | None = attr.ib(default=None, converter=optional_int_converter)


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosEvpnRoute:
    """EVPN Type 5 route parsed from Junos evpn.0 tables."""

    network: str = attr.ib(converter=normalized_network)
    route_distinguisher: str
    vrf: str
    protocol: str
    next_hop_ip: str | None
    next_hop_int: str | None
    active: bool
    admin: int = attr.ib(converter=int)
    local_preference: int | None = attr.ib(converter=optional_int_converter)
    as_path: Sequence[int]
    origin_type: str


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosBgpRoute:
    vrf: str
    network: str = attr.ib(converter=normalized_network)
    is_active: bool
    origin_protocol: str
    next_hop_ip: str
    next_hop_int: str
    preference: int = attr.ib(converter=int)
    metric: int | None = attr.ib(converter=optional_int_converter)
    local_preference: int = attr.ib(converter=int)
    as_path: Sequence[int | tuple[int, ...]]
    origin_type: str
    communities: tuple[str, ...] = attr.ib(converter=tuple, default=())
    # Whether the route was learned over iBGP (peer AS == local AS). Only the
    # detail form of `show route protocol bgp` has peer-as and local-as; None
    # when they are absent.
    is_ibgp: bool | None = None
    # The BGP AGGREGATOR attribute (AS, router ID) Junos prints after the AS
    # path ("Aggregator: 65001 1.1.1.1"); None when the route has none.
    aggregator: tuple[int, str] | None = None
