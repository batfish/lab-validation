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
    # None when Junos prints no as-path, as for a route it originates.
    as_path: Sequence[int] | None
    origin_type: str | None
    # As Junos prints them; None when not known (only the BGP detail output
    # has them).
    communities: tuple[str, ...] | None = None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosEvpnEthernetSegmentRoute:
    """EVPN Ethernet A-D (type 1) or Ethernet segment (type 4) route.

    Junos originates these for an Ethernet segment: an interface configured
    with an ``esi``, or, with EVPN-VXLAN, the type 05 ESI it derives for
    each VTEP's VNIs. ``esi`` is the 10-byte ESI as 20 hex digits. The
    destination is kept as Junos prints it, without the prefix length, e.g.
    ``1:10.255.0.2:0::112233445566778899::FFFF:FFFF`` or
    ``4:10.255.0.2:0::112233445566778899:10.255.0.2``.
    """

    route_type: int
    route_distinguisher: str
    esi: str
    destination: str
    protocol: str


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosEvpnInclusiveMulticastRoute:
    """EVPN inclusive multicast Ethernet tag route (type 3).

    Junos originates one for each EVPN instance (or, with EVPN-VXLAN, each
    VNI) that a PE takes part in, whatever its encapsulation. The
    destination is kept as Junos prints it, without the prefix length, e.g.
    ``3:10.255.0.2:100::100::10.255.0.2`` (RD ``10.255.0.2:100``, Ethernet
    tag 100, originating router 10.255.0.2).
    """

    route_distinguisher: str
    ethernet_tag: int
    originator_ip: str
    destination: str
    protocol: str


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
    # Only the detail form of `show route protocol bgp` has rt-tag; None when
    # the route has none or the output is the brief form.
    tag: int | None = attr.ib(default=None, converter=optional_int_converter)
