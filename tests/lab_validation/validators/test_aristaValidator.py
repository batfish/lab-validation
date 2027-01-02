import json
import math
from pathlib import Path

import attr
import pytest
from pybatfish.datamodel import (
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVrf,
    NextHopVtep,
)

from lab_validation.parsers.arista.models.interfaces import AristaInterface
from lab_validation.parsers.arista.models.routes import (
    AristaBgpRoute,
    AristaEvpnRoute,
    AristaIpRoute,
)
from lab_validation.validators.AristaValidator import AristaValidator
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.vxlan import VxlanVniProperties
from lab_validation.validators.utils.validation_utils import CostResult


def _up_interface(name: str) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        access_vlan=None,
        active=True,
        all_prefixes=[],
        allowed_vlans="",
        bandwidth=0,
        description=None,
        interface_type="VLAN",
        mtu=1500,
        native_vlan=None,
        speed=None,
        switchport=False,
        switchport_mode="NONE",
        vrf="default",
    )


def test_diff_routes_cost() -> None:
    arista_route = AristaIpRoute(
        network="1.1.1.1",
        protocol="ebgp",
        next_hop_ip="1.1.1.3",
        next_hop_int="iface",
        preference=1,
        metric=2,
        vrf="vrf",
        vni=None,
        vtep_ip=None,
    )

    batfish_route = MainRibRoute(
        network="1.1.1.1",
        protocol="bgp",
        next_hop=NextHopIp(ip="1.1.1.3"),
        admin=1,
        metric=2,
        tag=0,
        vrf="vrf",
    )

    assert AristaValidator._diff_routes_cost(arista_route, batfish_route) == []

    # network mismatch
    assert AristaValidator._diff_routes_cost(
        arista_route, attr.evolve(batfish_route, network="2.2.2.2")
    ) == [("network", math.inf)]

    # vrf mismatch
    assert AristaValidator._diff_routes_cost(
        arista_route, attr.evolve(batfish_route, vrf="other")
    ) == [("vrf", math.inf)]

    # protocol mismatch
    assert AristaValidator._diff_routes_cost(
        arista_route, attr.evolve(batfish_route, protocol="static")
    ) == [("protocol", math.inf)]

    # admin mismatch
    assert AristaValidator._diff_routes_cost(
        attr.evolve(arista_route, preference=5),
        batfish_route,
    ) == [("admin", 2.0)]

    # metric mismatch
    assert AristaValidator._diff_routes_cost(
        attr.evolve(arista_route, metric=20),
        batfish_route,
    ) == [("metric", 1.0)]

    # next hop mismatch
    assert AristaValidator._diff_routes_cost(
        attr.evolve(arista_route, protocol="static"),
        attr.evolve(
            batfish_route,
            protocol="static",
            next_hop=NextHopInterface(interface="ifac", ip="1.1.1.3"),
        ),
    ) == [("nhint", 5.0)]


@pytest.mark.parametrize(
    "arista_protocol,batfish_protocol",
    [
        ("ospfinterarea", "ospfIA"),
        ("ospfexternaltype1", "ospfE1"),
        ("ospfexternaltype2", "ospfE2"),
    ],
)
def test_compute_protocol_cost_ospf_route_types(
    arista_protocol: str, batfish_protocol: str
) -> None:
    assert (
        AristaValidator.compute_protocol_cost(arista_protocol, batfish_protocol) == []
    )
    # The EOS route type is one specific OSPF subtype, not intra-area.
    assert AristaValidator.compute_protocol_cost(arista_protocol, "ospf") == [
        ("ospf subtype", 1.0)
    ]


def test_compute_protocol_cost() -> None:
    # same value
    assert AristaValidator.compute_protocol_cost("ibgp", "ibgp") == []

    # bgp combinations
    assert AristaValidator.compute_protocol_cost("ebgp", "bgp") == []
    assert AristaValidator.compute_protocol_cost("ebgp", "ibgp") == [
        ("bgp subtype", 1.0)
    ]
    assert AristaValidator.compute_protocol_cost("ibgp", "bgp") == [
        ("bgp subtype", 1.0)
    ]

    # ospf
    assert AristaValidator.compute_protocol_cost("ospf", "ospfE1") == [
        ("ospf subtype", 1.0)
    ]

    # bgp aggregate
    assert AristaValidator.compute_protocol_cost("bgpaggregate", "aggregate") == []

    # EOS `ip route <prefix> Null0` static is reported as dropRoute; Batfish
    # models it as static.
    assert AristaValidator.compute_protocol_cost("droproute", "static") == []
    # dropRoute only matches static, not other protocols.
    assert AristaValidator.compute_protocol_cost("droproute", "connected") == [
        ("protocol", math.inf)
    ]

    # disparate
    assert AristaValidator.compute_protocol_cost("ibgp", "ospf") == [
        ("protocol", math.inf)
    ]


def test_diff_routes_cost_null0_static() -> None:
    """EOS reports `ip route <prefix> Null0` as a dropRoute with no vias; the
    parser sets next_hop_int=Null0. Batfish models it as a static route with a
    discard next hop. The pair should match with zero cost, but a static route
    with a real next hop must not match a dropRoute."""
    arista_route = AristaIpRoute(
        network="10.1.1.96/27",
        protocol="dropRoute",
        next_hop_ip=None,
        next_hop_int="Null0",
        preference=None,
        metric=None,
        vrf="default",
        vni=None,
        vtep_ip=None,
    )
    batfish_route = MainRibRoute(
        network="10.1.1.96/27",
        protocol="static",
        next_hop=NextHopDiscard(),
        admin=1,
        metric=0,
        tag=0,
        vrf="default",
    )

    assert AristaValidator._diff_routes_cost(arista_route, batfish_route) == []

    # Same protocol pairing, but Batfish resolves to a real next hop: the
    # next-hop term must still flag the mismatch.
    assert AristaValidator._diff_routes_cost(
        arista_route,
        attr.evolve(batfish_route, next_hop=NextHopIp(ip="10.0.0.1")),
    ) == [("asymmetric null route", 10.0)]


def test_compute_next_hop_cost() -> None:
    arista_route = AristaIpRoute(
        network="1.1.1.1",
        protocol="ebgp",
        next_hop_ip="1.1.1.3",
        next_hop_int="iface",
        preference=1,
        metric=2,
        vrf="vrf",
        vni=None,
        vtep_ip=None,
    )

    assert (
        AristaValidator.compute_next_hop_cost(arista_route, NextHopIp(ip="1.1.1.3"))
        == []
    )

    # both null
    assert (
        AristaValidator.compute_next_hop_cost(
            attr.evolve(arista_route, next_hop_int="Null0"),
            NextHopDiscard(),
        )
        == []
    )

    # Asymmetric null, both directions
    assert AristaValidator.compute_next_hop_cost(
        arista_route,
        NextHopDiscard(),
    ) == [("asymmetric null route", 10.0)]
    assert AristaValidator.compute_next_hop_cost(
        attr.evolve(arista_route, next_hop_int="Null0"), NextHopIp(ip="1.1.1.3")
    ) == [("asymmetric null route", 10.0)]

    #  next hop IP
    assert AristaValidator.compute_next_hop_cost(
        arista_route, NextHopIp(ip="1.1.1.1")
    ) == [("nhip", 1.0)]

    # nhint mismatch
    assert AristaValidator.compute_next_hop_cost(
        attr.evolve(arista_route, next_hop_int="Ethernet2"),
        NextHopInterface(interface="Ethernet1", ip="1.1.1.3"),
    ) == [("nhint", 5.0)]

    # nhint missing from Arista
    assert AristaValidator.compute_next_hop_cost(
        attr.evolve(arista_route, next_hop_int=None),
        NextHopInterface(interface="Ethernet1"),
    ) == [("asymmetric nhint", 5.0)]


def _route(
    network: str,
    protocol: str,
    next_hop_int: str,
    next_hop_ip: str | None = None,
    vrf: str = "vrf",
) -> AristaIpRoute:
    return AristaIpRoute(
        vrf=vrf,
        network=network,
        protocol=protocol,
        next_hop_int=next_hop_int,
        next_hop_ip=next_hop_ip,
        preference=None,
        metric=None,
        vni=None,
        vtep_ip=None,
    )


def _static_next_hop_cost(
    static_route: AristaIpRoute,
    batfish_ip: str,
    others: list[AristaIpRoute],
) -> CostResult:
    return AristaValidator.compute_next_hop_cost(
        static_route, NextHopIp(ip=batfish_ip), [static_route, *others]
    )


def test_compute_next_hop_cost_static_connected() -> None:
    static = _route("0.0.0.0/0", "static", "Ethernet3", "10.0.3.254")
    others = [
        _route("10.0.1.0/24", "connected", "Ethernet1"),
        _route("10.0.3.0/24", "connected", "Ethernet3"),
        # Another VRF's routes do not resolve the next hop.
        _route("10.0.1.77/32", "connected", "Ethernet3", vrf="other"),
    ]

    assert _static_next_hop_cost(static, "10.0.3.254", others) == []
    # In another interface's subnet.
    assert _static_next_hop_cost(static, "10.0.1.77", others) == [("nhip", 1.0)]
    # In the same subnet, but not the device's next hop.
    assert _static_next_hop_cost(static, "10.0.3.253", others) == [("nhip", 1.0)]


def test_compute_next_hop_cost_static_recursive() -> None:
    static = _route("172.17.211.0/24", "static", "Ethernet1", "10.10.30.1")
    others = [
        _route("10.10.0.0/16", "eBGP", "Ethernet2", "10.10.20.1"),
        _route("10.10.10.0/24", "eBGP", "Ethernet1", "10.10.30.1"),
        _route("10.10.10.0/24", "eBGP", "Ethernet3", "10.10.40.1"),
        _route("10.10.30.0/24", "connected", "Ethernet1"),
    ]

    # Longest match, either via of it.
    assert _static_next_hop_cost(static, "10.10.10.6", others) == []
    assert (
        _static_next_hop_cost(
            attr.evolve(static, next_hop_int="Ethernet3", next_hop_ip="10.10.40.1"),
            "10.10.10.6",
            others,
        )
        == []
    )
    # Resolves through the /16, which has other vias.
    assert _static_next_hop_cost(static, "10.10.11.6", others) == [("nhip", 1.0)]
    # A via with the right IP on the wrong interface.
    assert _static_next_hop_cost(
        attr.evolve(static, next_hop_int="Ethernet3"), "10.10.10.6", others
    ) == [("nhip", 1.0)]


def test_compute_next_hop_cost_static_unresolved() -> None:
    static = _route("0.0.0.0/0", "static", "Ethernet3", "10.0.3.254")
    others = [_route("10.0.3.0/24", "connected", "Ethernet3")]

    # The static route's own prefix does not resolve its next hop.
    assert _static_next_hop_cost(static, "203.0.113.9", others) == [("nhip", 1.0)]


def test_validate_main_rib_routes_static_next_hop() -> None:
    device_routes = [
        _route("10.0.3.0/24", "connected", "Ethernet3"),
        _route("0.0.0.0/0", "static", "Ethernet3", "10.0.3.254"),
    ]

    def failures(batfish_ip: str) -> dict:
        batfish_routes = [
            MainRibRoute(
                network=network,
                protocol=protocol,
                next_hop=next_hop,
                admin=admin,
                metric=0,
                tag=0,
                vrf="vrf",
            )
            for network, protocol, next_hop, admin in [
                ("10.0.3.0/24", "connected", NextHopInterface("Ethernet3"), 0),
                ("0.0.0.0/0", "static", NextHopIp(ip=batfish_ip), 1),
            ]
        ]
        return AristaValidator("unused")._validate_main_rib_routes(
            device_routes, batfish_routes
        )

    assert failures("10.0.3.254") == {}
    assert failures("203.0.113.9") != {}


def test_compute_next_hop_cost_vtep() -> None:
    arista_route = AristaIpRoute(
        vrf="default",
        network="10.3.255.6/32",
        next_hop_int=None,
        next_hop_ip="",
        protocol="eBGP",
        preference=200,
        metric=0,
        vni=50301,
        vtep_ip="192.168.254.6",
    )

    assert (
        AristaValidator.compute_next_hop_cost(
            arista_route, NextHopVtep(vni=50301, vtep="192.168.254.6")
        )
        == []
    )

    # mismatch
    assert AristaValidator.compute_next_hop_cost(
        arista_route, NextHopVtep(vni=5030, vtep="192.168.254.6")
    ) == [("vni", 1.0)]
    assert AristaValidator.compute_next_hop_cost(
        arista_route, NextHopVtep(vni=50301, vtep="192.168.254.7")
    ) == [("vtep", 1.0)]
    assert AristaValidator.compute_next_hop_cost(
        arista_route, NextHopVtep(vni=5030, vtep="192.168.254.7")
    ) == [("vni", 1.0), ("vtep", 1.0)]

    # incompat
    assert AristaValidator.compute_next_hop_cost(
        arista_route,
        NextHopDiscard(),
    ) == [("asymmetric vtep", 10.0)]
    assert AristaValidator.compute_next_hop_cost(
        attr.evolve(arista_route, vni=None, vtep_ip=""),
        NextHopVtep(vni=50301, vtep="192.168.254.6"),
    ) == [("asymmetric vtep", 10.0)]


def test_diff_bgp_routes_cost() -> None:
    arista_route = AristaBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        is_ecmp=False,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip="2.2.2.2",
        metric=0,
        local_preference=100,
        as_path=(1,),
        weight=1,
        origin_protocol="bgp",
        origin_type="igp",
    )
    batfish_route = BgpRibRoute(
        weight=1,
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
        protocol="bgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="1",
        origin_protocol="bgp",
        origin_type="igp",
        tag=0,
    )

    assert AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route) == []

    # network mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, network="2.2.2.2")
    ) == [("network", math.inf)]

    # vrf mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, vrf="other")
    ) == [("vrf", math.inf)]

    # bgp subtype mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, protocol="ibgp")
    ) == [("bgp subtype", 1.0)]

    # origin_type mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, origin_type="incomplete")
    ) == [("origin_type", 1.0)]

    # origin_protocol is None: skip protocol comparison
    assert (
        AristaValidator._diff_bgp_routes_cost(
            attr.evolve(arista_route, origin_protocol=None),
            attr.evolve(batfish_route, protocol="ibgp"),
        )
        == []
    )

    # metric mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        attr.evolve(arista_route, metric=20),
        batfish_route,
    ) == [("metric", 1.0)]

    # local preference mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        attr.evolve(arista_route, local_preference=20),
        batfish_route,
    ) == [("local preference", 1.0)]

    # as path mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        attr.evolve(arista_route, as_path=(1, 2)),
        batfish_route,
    ) == [("as path", 1.0)]

    # weight mismatch
    assert AristaValidator._diff_bgp_routes_cost(
        attr.evolve(arista_route, weight=10),
        batfish_route,
    ) == [("weight", 1.0)]


def test_diff_bgp_routes_cost_metric_local_origin() -> None:
    # Older EOS shows metric 1 for locally-originated non-/32 paths.
    arista_route = AristaBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        is_ecmp=False,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip=None,
        metric=1,
        local_preference=0,
        as_path=(),
        weight=0,
        origin_protocol=None,
        origin_type="igp",
    )
    batfish_route = BgpRibRoute(
        weight=0,
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopDiscard(),
        protocol="bgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="",
        origin_protocol="connected",
        origin_type="igp",
        tag=0,
    )

    assert AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route) == []
    assert (
        AristaValidator._diff_bgp_routes_cost(
            arista_route, attr.evolve(batfish_route, metric=1)
        )
        == []
    )
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, metric=50)
    ) == [("metric", 1.0)]

    # A host route is compared as-is.
    assert AristaValidator._diff_bgp_routes_cost(
        attr.evolve(arista_route, network="1.1.1.1/32"),
        attr.evolve(batfish_route, network="1.1.1.1/32"),
    ) == [("metric", 1.0)]

    # A received path with metric 1 is compared as-is.
    received = attr.evolve(
        arista_route, next_hop_ip="2.2.2.2", as_path=(1,), local_preference=100
    )
    received_batfish = attr.evolve(
        batfish_route, next_hop=NextHopIp(ip="2.2.2.2"), as_path="1"
    )
    assert AristaValidator._diff_bgp_routes_cost(received, received_batfish) == [
        ("metric", 1.0)
    ]


def test_diff_bgp_routes_cost_local_preference_local_origin() -> None:
    # ribd reports an explicit local preference 0 for locally-originated paths.
    arista_route = AristaBgpRoute(
        vrf="vrf",
        network="1.1.1.1/32",
        is_active=True,
        is_ecmp=False,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip=None,
        metric=0,
        local_preference=0,
        as_path=(),
        weight=0,
        origin_protocol=None,
        origin_type="igp",
    )
    batfish_route = BgpRibRoute(
        weight=0,
        vrf="vrf",
        network="1.1.1.1/32",
        next_hop=NextHopDiscard(),
        protocol="bgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="",
        origin_protocol="bgp",
        origin_type="igp",
        tag=0,
    )

    assert AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route) == []
    assert (
        AristaValidator._diff_bgp_routes_cost(
            arista_route, attr.evolve(batfish_route, local_preference=0)
        )
        == []
    )
    assert AristaValidator._diff_bgp_routes_cost(
        arista_route, attr.evolve(batfish_route, local_preference=50)
    ) == [("local preference", 1.0)]

    # A received path with explicit local preference 0 is compared as-is.
    received = attr.evolve(arista_route, next_hop_ip="2.2.2.2", as_path=(1,))
    received_batfish = attr.evolve(
        batfish_route, next_hop=NextHopIp(ip="2.2.2.2"), as_path="1"
    )
    assert AristaValidator._diff_bgp_routes_cost(received, received_batfish) == [
        ("local preference", 1.0)
    ]


def test_validate_bgp_rib_routes_ignore_non_best() -> None:
    arista_routes = [
        AristaBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=False,
            is_ecmp=False,
            is_ecmp_head=False,
            not_installed_reason=None,
            next_hop_ip="2.2.2.2",
            metric=0,
            local_preference=100,
            as_path=(1, 2),
            weight=1,
            origin_protocol="bgp",
            origin_type="igp",
        )
    ]
    failures = AristaValidator._validate_bgp_rib_routes(arista_routes, [])
    assert failures == {}


def test_is_best_bgp_route() -> None:
    inactive = AristaBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=False,
        is_ecmp=False,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip="2.2.2.2",
        metric=0,
        local_preference=100,
        as_path=(1, 2),
        weight=1,
        origin_protocol="bgp",
        origin_type="igp",
    )
    active = attr.evolve(inactive, is_active=True)
    rib_failure = attr.evolve(inactive, not_installed_reason="routeBestInactive")
    different_reason = attr.evolve(inactive, not_installed_reason="someOtherReason")
    ecmp_best = attr.evolve(inactive, is_ecmp=True)
    assert not AristaValidator.is_best_bgp_route(inactive)
    assert AristaValidator.is_best_bgp_route(active)
    assert AristaValidator.is_best_bgp_route(rib_failure)
    assert not AristaValidator.is_best_bgp_route(different_reason)
    assert AristaValidator.is_best_bgp_route(ecmp_best)


def _ecmp_path(**changes: object) -> AristaBgpRoute:
    path = AristaBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=False,
        is_ecmp=True,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip="2.2.2.2",
        metric=0,
        local_preference=100,
        as_path=(1, 2),
        weight=0,
        origin_protocol="bgp",
        origin_type="igp",
    )
    return attr.evolve(path, **changes)


def _bf_path(next_hop: str) -> BgpRibRoute:
    return BgpRibRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopIp(next_hop),
        protocol="bgp",
        metric=0,
        local_preference=100,
        weight=0,
        as_path=(1, 2),
        communities=[],
        origin_protocol="bgp",
        origin_type="igp",
        tag=None,
    )


@pytest.mark.parametrize("active_first", [True, False])
def test_validate_bgp_rib_routes_repeated_path(active_first: bool) -> None:
    """One Batfish path covers every copy of it that the device lists."""
    head = _ecmp_path(is_active=True)
    copy = _ecmp_path()
    paths = [head, copy, copy] if active_first else [copy, copy, head]
    assert AristaValidator._validate_bgp_rib_routes(paths, [_bf_path("2.2.2.2")]) == {}


@pytest.mark.parametrize("repeat", [None, frozenset({"3:3"})])
def test_validate_bgp_rib_routes_repeated_path_other_communities(
    repeat: frozenset[str] | None,
) -> None:
    head = _ecmp_path(is_active=True, communities=frozenset())
    copy = _ecmp_path(communities=repeat)
    paths = [head, copy]
    assert AristaValidator._validate_bgp_rib_routes(paths, [_bf_path("2.2.2.2")]) == {}


@pytest.mark.parametrize(
    "device,batfish,expected",
    [
        (None, ["1:1"], []),
        (frozenset({"1:1"}), ["1:1"], []),
        (frozenset({"1:1", "2:2"}), ["2:2"], [("communities", 1.0)]),
        (frozenset(), ["2:1:1"], [("communities", 1.0)]),
        (frozenset({"large:65001:1:1"}), ["large:65001:1:1"], []),
        (frozenset(), ["large:65001:1:1"], [("communities", 1.0)]),
        # Sites of origin.
        (frozenset({"3:65000:2"}), ["3:65000:2"], []),
        (frozenset({"259:167837953L:2"}), ["259:167837953L:2"], []),
        (frozenset({"515:4200000000L:7"}), ["515:4200000000L:7"], []),
        (frozenset(), ["3:65000:2"], [("communities", 1.0)]),
        (frozenset({"3:65000:2"}), ["2:65000:2"], [("communities", 1.0)]),
        # Other extended communities are not compared.
        (frozenset(), ["780:0:8"], []),
    ],
)
def test_diff_bgp_routes_cost_communities(
    device: frozenset[str] | None,
    batfish: list[str],
    expected: list[tuple[str, float]],
) -> None:
    arista_route = _ecmp_path(is_active=True, communities=device)
    batfish_route = attr.evolve(_bf_path("2.2.2.2"), communities=batfish)
    assert (
        AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route) == expected
    )


def test_parse_bgp_routes_communities(tmp_path: Path) -> None:
    path = {
        "asPathEntry": {"asPathType": "External", "asPath": "65001 i"},
        "nextHop": "10.0.0.0",
        "peerEntry": {"peerAddr": "10.0.0.0"},
        "routeType": {"active": True, "ecmp": False, "ecmpHead": False},
        "routeDetail": {
            "communityList": ["1:1"],
            "extCommunityList": [],
            "largeCommunityList": [],
        },
    }
    entry = {"address": "10.1.0.1", "bgpRoutePaths": [path]}
    text = json.dumps(
        {"vrfs": {"default": {"bgpRouteEntries": {"10.1.0.1/32": entry}}}}
    )
    (tmp_path / AristaValidator.SHOW_BGP_ROUTE_FILENAME).write_text(text)
    validator = AristaValidator(tmp_path)
    assert [r.communities for r in validator._parse_bgp_routes()] == [None]

    (tmp_path / AristaValidator.SHOW_BGP_DETAIL_FILENAME).write_text(text)
    assert [r.communities for r in validator._parse_bgp_routes()] == [{"1:1"}]


def test_validate_bgp_rib_routes_distinct_ecmp_path_is_missing() -> None:
    """An ECMP path unlike any matched one still needs a Batfish path."""
    paths = [_ecmp_path(is_active=True), _ecmp_path(next_hop_ip="3.3.3.3")]
    failures = AristaValidator._validate_bgp_rib_routes(paths, [_bf_path("2.2.2.2")])
    assert [k.split(":")[0] for k in failures] == ["Device only"]


def test_validate_bgp_rib_routes_ecmp_group_not_in_use() -> None:
    """EOS flags paths that tie each other as ECMP even when neither the head
    of their group nor any other of them is active."""
    paths = [
        _ecmp_path(is_active=True, is_ecmp=False),
        _ecmp_path(next_hop_ip="3.3.3.3", is_ecmp_head=True),
        _ecmp_path(next_hop_ip="4.4.4.4"),
    ]
    assert AristaValidator._validate_bgp_rib_routes(paths, [_bf_path("2.2.2.2")]) == {}


def test_validate_bgp_rib_routes_ecmp_path_of_active_head() -> None:
    """EOS 4.23 sets ecmpHead and not ecmp on the active path of a group."""
    paths = [
        _ecmp_path(is_active=True, is_ecmp=False, is_ecmp_head=True),
        _ecmp_path(next_hop_ip="3.3.3.3"),
    ]
    failures = AristaValidator._validate_bgp_rib_routes(paths, [_bf_path("2.2.2.2")])
    assert [k.split(":")[0] for k in failures] == ["Device only"]


def test_validate_bgp_rib_routes_local() -> None:
    expected_routes = [
        AristaBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            is_ecmp=False,
            is_ecmp_head=False,
            not_installed_reason=None,
            next_hop_ip=None,
            metric=0,
            local_preference=100,
            as_path=(),
            weight=32768,
            origin_protocol="bgp",
            origin_type="igp",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=32768,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopDiscard(),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = AristaValidator._validate_bgp_rib_routes(expected_routes, bf_routes)
    assert failures == {}


def test_compare_all_interfaces_equal() -> None:
    expected_interfaces = [
        AristaInterface(
            name="Ethernet0",
            bandwidth=int(1e5),
            mtu=1500,
            line=True,
            prefixes=("1.2.3.4/25",),
        )
    ]
    batfish_interfaces = [
        InterfaceProperties(
            name="Ethernet0",
            access_vlan=None,
            active=True,
            all_prefixes=["1.2.3.4/25"],
            allowed_vlans=None,
            bandwidth=int(1e8),
            description=None,
            native_vlan=None,
            mtu=1500,
            speed=int(1e3),
            switchport=False,
            switchport_mode=None,
            vrf="default",
        )
    ]
    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {}


def test_compare_all_interfaces_mismatch_active() -> None:
    expected_interfaces = [
        AristaInterface(
            name="Ethernet0",
            bandwidth=int(1e5),
            mtu=1500,
            line=True,
            prefixes=("1.2.3.4/25",),
        )
    ]
    batfish_interfaces = [
        InterfaceProperties(
            name="Ethernet0",
            access_vlan=None,
            active=False,
            all_prefixes=["1.2.3.4/25"],
            allowed_vlans=None,
            bandwidth=int(1e8),
            description=None,
            native_vlan=None,
            mtu=1500,
            speed=int(1e3),
            switchport=False,
            switchport_mode=None,
            vrf="default",
        )
    ]
    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {"ethernet0": {"active": "Batfish: False, Arista: True"}}


@pytest.mark.xfail
def test_compare_all_interfaces_mismatch_mtu() -> None:
    expected_interfaces = [
        AristaInterface(
            name="Ethernet0",
            bandwidth=int(1e5),
            mtu=9214,
            line=True,
            prefixes=("1.2.3.4/25",),
        )
    ]
    batfish_interfaces = [
        InterfaceProperties(
            name="Ethernet0",
            access_vlan=None,
            active=True,
            all_prefixes=["1.2.3.4/25"],
            allowed_vlans=None,
            bandwidth=int(1e8),
            description=None,
            native_vlan=None,
            mtu=1500,
            speed=int(1e3),
            switchport=False,
            switchport_mode=None,
            vrf="default",
        )
    ]
    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {"ethernet0": {"mtu": "Batfish: 1500, Arista: 9214"}}


def test_compare_all_interfaces_missing() -> None:
    expected_interfaces = [
        AristaInterface(name="Ethernet0", bandwidth=int(1e5), mtu=1500, line=True)
    ]
    batfish_interfaces = []

    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {
        "ethernet0": f"Missing interface in Batfish: {expected_interfaces[0]}"
    }


def test_compare_all_interfaces_missing_vlan() -> None:
    expected_interfaces = [
        AristaInterface(name="vlan100", bandwidth=int(1e5), mtu=1500, line=True)
    ]
    batfish_interfaces = []

    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {}


def test_compare_all_interfaces_vlan_in_batfish() -> None:
    """A VLAN interface in Batfish is compared, configured or not."""
    device = [AristaInterface(name="Vlan100", bandwidth=0, mtu=1500, line=False)]
    batfish = [_up_interface("Vlan100")]

    failures = AristaValidator._compare_all_interfaces(device, batfish)

    assert failures == {"vlan100": {"active": "Batfish: True, Arista: False"}}


def test_compare_all_interfaces_missing_configured_vlan() -> None:
    device = [AristaInterface(name="Vlan100", bandwidth=0, mtu=1500, line=True)]

    failures = AristaValidator._compare_all_interfaces(
        device, [], configured_vlans={"vlan100"}
    )

    assert failures == {"vlan100": f"Missing interface in Batfish: {device[0]}"}


@pytest.mark.parametrize(
    "config_dir",
    # A lab with configs_from_startup keeps the running config under show/.
    ["configs/r1", "show/r1"],
)
def test_validate_interface_properties_configured_vlans(
    tmp_path, config_dir: str
) -> None:
    device_path = tmp_path / "show" / "r1"
    device_path.mkdir(parents=True)
    (tmp_path / config_dir).mkdir(parents=True, exist_ok=True)
    (tmp_path / config_dir / "show_running-config.txt").write_text(
        "vlan 200\n!\ninterface Vlan100\n   ip address 10.0.0.1/24\n!\n"
    )
    # Vlan4094 is a VLAN interface EOS created for an L3 VNI.
    (device_path / AristaValidator.SHOW_INTERFACES_FILENAME).write_text(
        json.dumps(
            {
                "interfaces": {
                    name: {
                        "name": name,
                        "bandwidth": 0,
                        "mtu": 1500,
                        "lineProtocolStatus": "up",
                        "interfaceStatus": "connected",
                        "interfaceAddress": [],
                    }
                    for name in ("Vlan100", "Vlan4094")
                }
            }
        )
    )

    failures = AristaValidator(device_path).validate_interface_properties([], set())

    assert list(failures) == ["vlan100"]


@pytest.mark.parametrize(
    "device, batfish, matches",
    [
        ((), [], True),
        (("10.0.0.1/24", "10.0.1.1/24"), ["10.0.1.1/24", "10.0.0.1/24"], True),
        (("10.0.0.1/24",), [], False),
        (("10.0.0.1/24", "10.0.1.1/24"), ["10.0.0.1/24"], False),
        (("10.0.0.1/24",), ["10.0.0.1/25"], False),
        (("10.0.0.1/24",), ["10.0.0.1/24", "10.0.1.1/24"], False),
        ((), ["10.0.0.1/24"], False),
    ],
)
def test_compare_all_interfaces_addresses(
    device: tuple[str, ...], batfish: list[str], matches: bool
) -> None:
    failures = AristaValidator._compare_all_interfaces(
        [
            AristaInterface(
                name="Vlan100", bandwidth=0, mtu=1500, line=True, prefixes=device
            )
        ],
        [attr.evolve(_up_interface("Vlan100"), all_prefixes=batfish)],
    )

    expected = (
        {}
        if matches
        else {
            "vlan100": {
                "ipv4 address": f"Batfish: {sorted(batfish)}, Arista: {sorted(device)}"
            }
        }
    )
    assert failures == expected


_VLAN_CONFIG = """\
ip virtual-router mac-address 00:1c:73:00:00:99
!
interface Vlan100
   vrf RED
   ip address virtual 10.0.0.1/24
!
interface Vlan200
   vrf forwarding BLUE
   ip address 10.0.2.2/24
   ip virtual-router address 10.0.2.1
!
interface Vlan300
   ip address virtual 10.0.3.1/24
!
ip address virtual source-nat vrf RED address 192.0.2.1
ip address virtual source-nat vrf BLUE address 192.0.2.2
ip address virtual source-nat address 192.0.2.3
!
"""


@pytest.mark.parametrize(
    "interface, device, added, matches",
    [
        # The source-nat address of the interface's VRF.
        ("Vlan100", "10.0.0.1/24", "192.0.2.1/32", True),
        ("Vlan300", "10.0.3.1/24", "192.0.2.3/32", True),
        # Of another VRF, or with another length.
        ("Vlan100", "10.0.0.1/24", "192.0.2.3/32", False),
        ("Vlan100", "10.0.0.1/24", "192.0.2.1/24", False),
        # An interface without `ip address virtual` gets none.
        ("Vlan200", "10.0.2.2/24", "192.0.2.2/32", False),
        # The virtual-router address, with the subnet's length.
        ("Vlan200", "10.0.2.2/24", "10.0.2.1/24", True),
        ("Vlan200", "10.0.2.2/24", "10.0.2.1/32", False),
        # On another interface.
        ("Vlan100", "10.0.0.1/24", "10.0.2.1/24", False),
    ],
)
def test_validate_interface_properties_addresses_batfish_adds(
    tmp_path, interface: str, device: str, added: str, matches: bool
) -> None:
    device_path = tmp_path / "show" / "r1"
    device_path.mkdir(parents=True)
    (tmp_path / "configs" / "r1").mkdir(parents=True)
    (tmp_path / "configs" / "r1" / "show_running-config.txt").write_text(_VLAN_CONFIG)
    address, length = device.split("/")
    (device_path / AristaValidator.SHOW_INTERFACES_FILENAME).write_text(
        json.dumps(
            {
                "interfaces": {
                    interface: {
                        "name": interface,
                        "bandwidth": 0,
                        "mtu": 1500,
                        "lineProtocolStatus": "up",
                        "interfaceStatus": "connected",
                        "interfaceAddress": [
                            {
                                "primaryIp": {
                                    "address": address,
                                    "maskLen": int(length),
                                },
                                "secondaryIpsOrderedList": [],
                                "virtualIp": {"address": "0.0.0.0", "maskLen": 0},
                                "virtualSecondaryIpsOrderedList": [],
                            }
                        ],
                    }
                }
            }
        )
    )
    batfish = attr.evolve(_up_interface(interface), all_prefixes=[device, added])

    failures = AristaValidator(device_path).validate_interface_properties(
        [batfish], set()
    )

    assert (failures == {}) == matches, failures


def test_compare_all_interfaces_extra() -> None:
    expected_interfaces = []
    batfish_interfaces = [
        InterfaceProperties(
            name="Ethernet0",
            access_vlan=None,
            active=True,
            all_prefixes=["1.2.3.4/25"],
            allowed_vlans=None,
            bandwidth=int(1e8),
            description=None,
            native_vlan=None,
            mtu=1500,
            speed=int(1e3),
            switchport=False,
            switchport_mode=None,
            vrf="default",
        )
    ]
    failures = AristaValidator._compare_all_interfaces(
        expected_interfaces, batfish_interfaces
    )
    assert failures == {
        "ethernet0": f"Extra interface in Batfish: {batfish_interfaces[0]}"
    }


def test_validate_evpn_rib_routes_equal() -> None:
    arista_route = AristaEvpnRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip="2.2.2.2",
        local_preference=100,
        as_path=(1,),
        weight=1,
        as_path_type="Internal",
        origin="Igp",
        origin_protocol="ibgp",
        route_distinguisher="rd",
    )

    batfish_route = EvpnRibRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
        protocol="ibgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="1",
        origin_protocol="connected",
        origin_type="IGP",
        tag=0,
        route_distinguisher="rd",
    )

    assert AristaValidator._diff_evpn_routes_cost(arista_route, batfish_route) == []

    # network mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, network="2.2.2.2")
    ) == [("network", math.inf)]

    # vrf mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, vrf="other")
    ) == [("vrf", math.inf)]

    # route distinguisher mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, route_distinguisher="rdd")
    ) == [("route_distinguisher", math.inf)]

    # bgp subtype mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, protocol="bgp")
    ) == [("bgp subtype", 1.0)]

    # origin_protocol is None: skip protocol comparison
    assert (
        AristaValidator._diff_evpn_routes_cost(
            attr.evolve(arista_route, origin_protocol=None),
            attr.evolve(batfish_route, protocol="bgp"),
        )
        == []
    )

    # next hop ip mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route,
        attr.evolve(
            batfish_route, next_hop=NextHopInterface(interface="iface", ip="3.3.3.3")
        ),
    ) == [("next_hop_ip", 10.0)]

    # local preference mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, local_preference=10)
    ) == [("local_preference", 1.0)]

    # as path mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, as_path=[1, 2])
    ) == [("as_path", 1.0)]

    # origin type mismatch
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, origin_type="EGP")
    ) == [("origin_type", 1.0)]

    # MED: absent on the device matches 0
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, metric=50)
    ) == [("metric", 1.0)]
    assert (
        AristaValidator._diff_evpn_routes_cost(
            attr.evolve(arista_route, med=50), attr.evolve(batfish_route, metric=50)
        )
        == []
    )
    assert AristaValidator._diff_evpn_routes_cost(
        attr.evolve(arista_route, med=50), batfish_route
    ) == [("metric", 1.0)]


def test_diff_evpn_routes_cost_communities() -> None:
    arista_route = AristaEvpnRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip=None,
        local_preference=100,
        as_path=(),
        weight=0,
        as_path_type="Local",
        origin="Igp",
        origin_protocol=None,
        route_distinguisher="rd",
        communities=frozenset({"100:1", "2:20:20", "514:4200000000L:7", "3:65000:5"}),
    )
    batfish_route = EvpnRibRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopDiscard(),
        protocol="bgp",
        metric=0,
        # Other extended and large communities are not compared.
        communities=(
            "100:1",
            "2:20:20",
            "514:4200000000L:7",
            "3:65000:5",
            "780:0:8",
            "large:65000:1:2",
        ),
        local_preference=100,
        as_path="",
        origin_protocol="connected",
        origin_type="IGP",
        tag=0,
        route_distinguisher="rd",
    )
    assert AristaValidator._diff_evpn_routes_cost(arista_route, batfish_route) == []

    for communities in (
        ("100:1", "2:1:1", "514:4200000000L:7", "3:65000:5"),
        ("2:20:20", "514:4200000000L:7", "3:65000:5"),
        ("100:1", "2:20:20", "514:4200000000L:7", "3:65000:5", "100:2"),
        ("100:1", "2:20:20", "514:4200000000L:7"),
    ):
        assert AristaValidator._diff_evpn_routes_cost(
            arista_route, attr.evolve(batfish_route, communities=communities)
        ) == [("communities", 1.0)]

    # Not collected: not compared.
    assert (
        AristaValidator._diff_evpn_routes_cost(
            attr.evolve(arista_route, communities=None),
            attr.evolve(batfish_route, communities=()),
        )
        == []
    )


def test_parse_evpn_routes_communities(tmp_path: Path) -> None:
    route = {
        "routeKeyDetail": {"ipGenPrefix": "10.1.0.1/32", "rd": "10.255.0.1:1"},
        "evpnRoutePaths": [
            {
                "asPathEntry": {"asPath": "i", "asPathType": "Local"},
                "nextHop": "",
                "routeType": {"active": True, "origin": "Igp"},
                "routeDetail": {
                    "communities": ["100:1"],
                    "extCommunities": ["Route-Target-AS:20:20"],
                },
            }
        ],
    }
    text = json.dumps({"vrf": "default", "evpnRoutes": {"key": route}})
    (tmp_path / AristaValidator.SHOW_EVPN_FILENAME).write_text(text)
    validator = AristaValidator(tmp_path)
    assert [r.communities for r in validator._parse_evpn_routes()] == [None]

    (tmp_path / AristaValidator.SHOW_EVPN_DETAIL_FILENAME).write_text(text)
    assert [r.communities for r in validator._parse_evpn_routes()] == [
        frozenset({"100:1", "2:20:20"})
    ]


def test_diff_evpn_routes_cost_special_nhip_cases() -> None:
    arista_route = AristaEvpnRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip=None,
        local_preference=100,
        as_path=(1,),
        weight=1,
        as_path_type="Internal",
        origin="Igp",
        origin_protocol="ibgp",
        route_distinguisher="rd",
    )

    batfish_route = EvpnRibRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopDiscard(),
        protocol="ibgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="1",
        origin_protocol="connected",
        origin_type="IGP",
        tag=0,
        route_distinguisher="rd",
    )

    # Both routes have no NHIP (Arista None, Batfish NextHopDiscard)
    assert AristaValidator._diff_evpn_routes_cost(arista_route, batfish_route) == []

    # Arista has NHIP but Batfish is NextHopDiscard
    assert AristaValidator._diff_evpn_routes_cost(
        attr.evolve(arista_route, next_hop_ip="2.2.2.2"), batfish_route
    ) == [("next_hop_ip", 10.0)]

    # Batfish has a real next hop IP but Arista has None
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route,
        attr.evolve(batfish_route, next_hop=NextHopIp(ip="2.2.2.2")),
    ) == [("next_hop_ip", 10.0)]


def test_diff_evpn_routes_cost_special_localpref_cases() -> None:
    arista_route = AristaEvpnRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip="2.2.2.2",
        local_preference=None,
        as_path=(1,),
        weight=1,
        as_path_type="Internal",
        origin="Igp",
        origin_protocol="ibgp",
        route_distinguisher="rd",
    )

    batfish_route = EvpnRibRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
        protocol="ibgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="1",
        origin_protocol="connected",
        origin_type="IGP",
        tag=0,
        route_distinguisher="rd",
    )

    # Arista route with None for local pref has the BGP default of 100
    assert AristaValidator._diff_evpn_routes_cost(arista_route, batfish_route) == []

    # Arista route has a not-none value for local pref, or batfish has a nonzero value
    assert AristaValidator._diff_evpn_routes_cost(
        attr.evolve(arista_route, local_preference=10), batfish_route
    ) == [("local_preference", 1.0)]
    assert AristaValidator._diff_evpn_routes_cost(
        arista_route, attr.evolve(batfish_route, local_preference=0)
    ) == [("local_preference", 1.0)]

    # An explicit 0 on a received path is compared as-is
    assert AristaValidator._diff_evpn_routes_cost(
        attr.evolve(arista_route, local_preference=0), batfish_route
    ) == [("local_preference", 1.0)]

    # A locally-originated path has no next hop and an empty AS path
    arista_local = attr.evolve(
        arista_route, next_hop_ip=None, as_path=(), as_path_type="Local"
    )
    batfish_local = attr.evolve(batfish_route, next_hop=NextHopDiscard(), as_path="")
    assert AristaValidator._diff_evpn_routes_cost(arista_local, batfish_local) == []
    assert AristaValidator._diff_evpn_routes_cost(
        arista_local, attr.evolve(batfish_local, local_preference=0)
    ) == [("local_preference", 1.0)]

    # An explicit 0 on a locally-originated path matches 0 or 100
    arista_local_zero = attr.evolve(arista_local, local_preference=0)
    for local_preference in (0, 100):
        batfish_zero = attr.evolve(batfish_local, local_preference=local_preference)
        assert (
            AristaValidator._diff_evpn_routes_cost(arista_local_zero, batfish_zero)
            == []
        )


def test_compute_next_hop_cost_rfc5549_unnumbered() -> None:
    """Arista IPv6 link-local next-hop matches Batfish's synthetic 169.254.x.x."""
    arista_route = AristaIpRoute(
        network="10.0.0.1/32",
        protocol="eBGP",
        next_hop_ip="fe80::a8c1:abff:fe02:b602",
        next_hop_int="Ethernet1",
        preference=200,
        metric=0,
        vrf="default",
        vni=None,
        vtep_ip=None,
    )

    # IPv6 link-local on the device matches Batfish's 169.254.x.x on the
    # same interface with zero cost.
    assert (
        AristaValidator.compute_next_hop_cost(
            arista_route,
            NextHopInterface(interface="Ethernet1", ip="169.254.0.1"),
        )
        == []
    )

    # A different Batfish interface is still an nhint mismatch.
    assert AristaValidator.compute_next_hop_cost(
        arista_route,
        NextHopInterface(interface="Ethernet2", ip="169.254.0.1"),
    ) == [("nhint", 5.0)]

    # A non-link-local IPv4 Batfish next-hop is not the unnumbered case.
    assert AristaValidator.compute_next_hop_cost(
        arista_route,
        NextHopInterface(interface="Ethernet1", ip="10.0.0.1"),
    ) == [("nhip", 1.0)]


def test_diff_bgp_routes_cost_rfc5549_unnumbered() -> None:
    """RFC 5549 unnumbered: Arista uses 'fe80::...%EtN' zone IDs, Batfish uses
    169.254.x.x paired with the outgoing interface. Pairing must match by
    interface (zone id vs next_hop_int), and the nhip difference is expected."""
    arista_route = AristaBgpRoute(
        vrf="default",
        network="10.0.0.1/32",
        is_active=True,
        is_ecmp=True,
        is_ecmp_head=False,
        not_installed_reason=None,
        next_hop_ip="fe80::a8c1:abff:fe02:b602%Et1",
        metric=0,
        local_preference=100,
        as_path=(65000,),
        weight=0,
        origin_protocol="bgp",
        origin_type="igp",
    )
    batfish_route_et1 = BgpRibRoute(
        weight=0,
        vrf="default",
        network="10.0.0.1/32",
        next_hop=NextHopInterface(interface="Ethernet1", ip="169.254.0.1"),
        protocol="bgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="65000",
        origin_protocol="bgp",
        origin_type="igp",
        tag=0,
    )

    # Same interface: zero cost.
    assert AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route_et1) == []

    # Different interface: nhint cost, ensuring the matcher can pair by
    # interface across parallel ECMP paths.
    batfish_route_et2 = attr.evolve(
        batfish_route_et1,
        next_hop=NextHopInterface(interface="Ethernet2", ip="169.254.0.1"),
    )
    assert AristaValidator._diff_bgp_routes_cost(arista_route, batfish_route_et2) == [
        ("nhint", 5.0)
    ]


def _bf_switchport_iface(name: str, mode: str | None) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        access_vlan=None,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=int(1e8),
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=int(1e3),
        switchport=mode not in (None, "NONE"),
        switchport_mode=mode,
        vrf="default",
    )


def test_compare_all_interfaces_switchport_mode() -> None:
    device = [
        AristaInterface(name=n, bandwidth=int(1e5), mtu=1500, line=True)
        for n in ("Ethernet1", "Port-Channel1", "Loopback0")
    ]
    modes = {"Ethernet1": "ACCESS", "Port-Channel1": "TRUNK"}
    matching = [
        _bf_switchport_iface("Ethernet1", "ACCESS"),
        _bf_switchport_iface("Port-Channel1", "TRUNK"),
        _bf_switchport_iface("Loopback0", "NONE"),
    ]
    assert AristaValidator._compare_all_interfaces(device, matching, modes) == {}
    differing = [
        _bf_switchport_iface("Ethernet1", "TRUNK"),
        _bf_switchport_iface("Port-Channel1", "TRUNK"),
        _bf_switchport_iface("Loopback0", "ACCESS"),
    ]
    assert AristaValidator._compare_all_interfaces(device, differing, modes) == {
        "ethernet1": {"switchport_mode": "Batfish: TRUNK, Arista: ACCESS"},
        "loopback0": {"switchport_mode": "Batfish: ACCESS, Arista: NONE"},
    }
    # Without the collected command, the mode is not compared.
    assert AristaValidator._compare_all_interfaces(device, differing) == {}


def test_compute_next_hop_cost_vrf() -> None:
    route = AristaIpRoute(
        network="10.9.0.0/24",
        protocol="static",
        next_hop_ip="10.0.2.2",
        next_hop_int="Ethernet2",
        preference=1,
        metric=0,
        vrf="A",
        vni=None,
        vtep_ip=None,
        egress_vrf="B",
    )
    assert AristaValidator.compute_next_hop_cost(route, NextHopVrf(vrf="B")) == []
    assert AristaValidator.compute_next_hop_cost(route, NextHopVrf(vrf="C")) == [
        ("next_hop_vrf", 5.0)
    ]
    assert AristaValidator.compute_next_hop_cost(
        attr.evolve(route, egress_vrf=None), NextHopVrf(vrf="B")
    ) == [("next_hop_vrf", 5.0)]


def _vni(vni: int, vlan: int | None, flood: set[str] | None) -> VxlanVniProperties:
    return VxlanVniProperties(
        node="leaf1",
        vrf="default",
        vni=vni,
        vlan=vlan,
        local_vtep_ip="10.255.0.1",
        multicast_group=None if flood is not None else "239.1.1.1",
        vtep_flood_list=None if flood is None else frozenset(flood),
    )


def test_validate_vxlan_vni_properties_match() -> None:
    assert (
        AristaValidator._validate_vxlan_vni_properties(
            {10010: 10, 10020: 20},
            {10: frozenset({"10.255.0.2"})},
            [_vni(10010, 10, {"10.255.0.2"}), _vni(10020, 20, set())],
        )
        == {}
    )


def test_validate_vxlan_vni_properties_vlan_not_listed_floods_to_none() -> None:
    # The device does not list VLAN 20, so VNI 10020 floods to no VTEP.
    assert AristaValidator._validate_vxlan_vni_properties(
        {10010: 10, 10020: 20},
        {10: frozenset({"10.255.0.2"})},
        [_vni(10010, 10, {"10.255.0.2"}), _vni(10020, 20, {"10.255.0.2"})],
    ) == {10020: {"vtep_flood_list": {"device": [], "batfish": ["10.255.0.2"]}}}


def test_validate_vxlan_vni_properties_missing_and_extra() -> None:
    assert AristaValidator._validate_vxlan_vni_properties(
        {10010: 10},
        {},
        [_vni(10010, 11, None), _vni(10030, 30, set()), _vni(5000, None, set())],
    ) == {
        10010: {
            "vlan": {"device": 10, "batfish": 11},
            "vtep_flood_list": {"device": [], "batfish": "multicast group 239.1.1.1"},
        },
        10030: {"device": "not an L2 VNI", "batfish": "L2 VNI"},
    }
    assert AristaValidator._validate_vxlan_vni_properties({10010: 10}, {}, []) == {
        10010: "VNI missing in Batfish"
    }


def test_validate_vxlan_vni_properties_skips_without_data(tmp_path) -> None:
    assert AristaValidator(tmp_path).validate_vxlan_vni_properties([]) is None
    (tmp_path / AristaValidator.SHOW_VXLAN_VNI_FILENAME).write_text(
        '{"vxlanIntfs": {}}'
    )
    (tmp_path / AristaValidator.SHOW_VXLAN_FLOOD_VTEP_FILENAME).write_text(
        '{"floodMap": {}}'
    )
    assert AristaValidator(tmp_path).validate_vxlan_vni_properties([]) is None


def test_validate_evpn_rib_routes_one_imet_route_per_vni() -> None:
    """Two type 3 routes under one RD that differ only in Ethernet tag (VNI)
    are two routes: one Batfish route matches one of them, not both."""

    def imet(eti: int) -> AristaEvpnRoute:
        return AristaEvpnRoute(
            vrf="default",
            is_active=True,
            network="10.255.0.1",
            next_hop_ip=None,
            local_preference=None,
            as_path=(),
            as_path_type="Local",
            weight=0,
            origin="Igp",
            origin_protocol=None,
            route_distinguisher="10.255.0.1:1",
            ethernet_tag=eti,
        )

    batfish_route = EvpnRibRoute(
        vrf="default",
        network="10.255.0.1/32",
        next_hop=NextHopDiscard(),
        protocol="bgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="",
        origin_protocol=None,
        origin_type="IGP",
        tag=0,
        route_distinguisher="10.255.0.1:1",
    )
    failures = AristaValidator("unused")._validate_evpn_rib_routes(
        [imet(10010), imet(10020)], [batfish_route]
    )
    assert len(failures) == 1
    assert "ethernet_tag=10020" in next(iter(failures))
