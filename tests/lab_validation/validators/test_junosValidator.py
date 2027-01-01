import json
import math
from pathlib import Path
from typing import Any

import attr
import pytest
from pybatfish.datamodel import NextHopDiscard, NextHopInterface, NextHopIp
from pybatfish.datamodel.route import NextHop, NextHopVtep

from lab_validation.parsers.junos.commands.interfaces import _to_bandwidth
from lab_validation.parsers.junos.commands.isis import JunosIsisInterfaceLevel
from lab_validation.parsers.junos.models.interfaces import (
    JunosInterface,
    JunosInterfaceState,
)
from lab_validation.parsers.junos.models.routes import (
    JunosBgpRoute,
    JunosEvpnEthernetSegmentRoute,
    JunosEvpnInclusiveMulticastRoute,
    JunosEvpnRoute,
    JunosMainRibRoute,
)
from lab_validation.parsers.junos.models.vlans import JunosVlan, JunosVlanName
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.runtime_data import InterfaceRuntimeData
from lab_validation.validators.JunosValidator import (
    JunosValidator,
    _bgp_routes_cost,
    _canonicalize_community,
    _compute_nexthop_cost,
    _compute_protocol_cost,
    _routes_cost,
    _snapshot_has_communities,
    filter_route,
)


def test_routes_cost() -> None:
    junos_route = JunosMainRibRoute(
        network="1.1.1.1/32",
        protocol="BGP",
        next_hop_ip="1.1.1.2",
        next_hop_int="iface",
        admin=1,
        metric=2,
        vrf="vrf",
        nh_type=None,
        active=True,
        tag=0,
    )
    batfish_route = MainRibRoute(
        network="1.1.1.1/32",
        protocol="ibgp",
        next_hop=NextHopIp(ip="1.1.1.2"),
        admin=1,
        metric=2,
        tag=0,
        vrf="vrf",
    )
    # Routes are compatible
    assert _routes_cost(junos_route, batfish_route) == []

    # Wrong vrf -> routes are incompatible
    assert _routes_cost(junos_route, attr.evolve(batfish_route, vrf="vrf2")) == [
        ("vrf", math.inf)
    ]

    # Wrong network -> routes are incompatible
    assert _routes_cost(
        junos_route, attr.evolve(batfish_route, network="1.1.1.1/30")
    ) == [("network", math.inf)]

    # Wrong protocol -> routes are incompatible
    assert _routes_cost(junos_route, attr.evolve(batfish_route, protocol="ospf")) == [
        ("protocol", math.inf)
    ]

    # Wrong metric -> routes are incompatible
    assert _routes_cost(junos_route, attr.evolve(batfish_route, metric=5)) == [
        ("metric", 1.0)
    ]

    # Wrong admin -> routes are incompatible
    assert _routes_cost(junos_route, attr.evolve(batfish_route, admin=5)) == [
        ("admin", 1.0)
    ]

    # Wrong tag -> routes are incompatible
    assert _routes_cost(junos_route, attr.evolve(batfish_route, tag=1000)) == [
        ("tag", 1.0)
    ]

    # Matching tag (device tag set, Batfish agrees) -> no cost
    assert (
        _routes_cost(
            attr.evolve(junos_route, tag=1000),
            attr.evolve(batfish_route, tag=1000),
        )
        == []
    )


@pytest.mark.parametrize(
    "protocol,batfish_protocol,expected",
    [
        ("BGP", "bgp", []),
        ("EVPN", "ibgp", []),
        ("Static", "static", [("tag", 1.0)]),
    ],
)
def test_routes_cost_missing_tag(
    protocol: str, batfish_protocol: str, expected: list[tuple[str, float]]
) -> None:
    """`show route` omits the tag of BGP and EVPN routes."""
    junos_route = JunosMainRibRoute(
        network="1.1.1.1/32",
        protocol=protocol,
        next_hop_ip="1.1.1.2",
        next_hop_int="iface",
        admin=1,
        metric=2,
        vrf="vrf",
        nh_type=None,
        active=True,
    )
    batfish_route = MainRibRoute(
        network="1.1.1.1/32",
        protocol=batfish_protocol,
        next_hop=NextHopIp(ip="1.1.1.2"),
        admin=1,
        metric=2,
        tag=999,
        vrf="vrf",
    )
    assert _routes_cost(junos_route, batfish_route) == expected


@pytest.mark.parametrize(
    "detail_tag,batfish_tag,matches",
    [
        ("100", 100, True),
        ("100", 200, False),
        (None, None, True),
        (None, 200, False),
    ],
)
def test_main_rib_bgp_tag_from_detail(
    tmp_path: Path,
    detail_tag: str | None,
    batfish_tag: int | None,
    matches: bool,
) -> None:
    entry = {
        "active-tag": [{"data": "*"}],
        "protocol-name": [{"data": "BGP"}],
        "preference": [{"data": "170"}],
        "local-preference": [{"data": "100"}],
        "nh": [{"to": [{"data": "10.0.0.1"}], "via": [{"data": "ge-0/0/0.0"}]}],
    }
    detail_entry = entry | {"as-path": [{"data": "AS path: 65001 I"}]}
    if detail_tag is not None:
        detail_entry["rt-tag"] = [{"data": detail_tag}]
    for filename, rt_entry in (
        (JunosValidator.SHOW_ROUTE_FILENAME, entry),
        (JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME, detail_entry),
    ):
        table = {
            "table-name": [{"data": "inet.0"}],
            "rt": [
                {
                    "rt-destination": [{"data": "10.1.0.0/24"}],
                    "rt-entry": [rt_entry],
                }
            ],
        }
        (tmp_path / filename).write_text(
            json.dumps({"route-information": [{"route-table": [table]}]})
        )
    batfish_route = MainRibRoute(
        network="10.1.0.0/24",
        protocol="bgp",
        next_hop=NextHopIp(ip="10.0.0.1"),
        admin=170,
        metric=0,
        tag=batfish_tag,
        vrf="default",
    )

    failures = JunosValidator(tmp_path).validate_main_rib_routes([batfish_route])

    assert (failures == {}) == matches


def test_nexthop_cost_static_routes() -> None:
    """Test next-hop costs for different types of static next-hop routes."""
    junos_route = JunosMainRibRoute(
        vrf="default",
        network="0.0.0.0/0",
        protocol="Static",
        admin=5,
        metric=0,
        next_hop_ip="10.12.1.1",
        next_hop_int="xe-0/0/1.0",
        nh_type=None,
        active=True,
    )
    # Batfish NHIP routes are compatible with Junos routes that have a resolved NHINT
    assert _compute_nexthop_cost(junos_route, NextHopIp(ip="10.12.1.1")) == []
    # Since Batfish shows protocol NHOP while Junos shows resolved, cannot enforce
    # that they appear equal
    assert _compute_nexthop_cost(junos_route, NextHopIp(ip="10.12.1.2")) == []

    # Also compatible if it's a Batfish NHINT + NHIP route.
    assert (
        _compute_nexthop_cost(
            junos_route, NextHopInterface(interface="xe-0/0/1.0", ip="10.12.1.1")
        )
        == []
    )
    # Incompatible if either NHIP or NHINT is wrong
    assert _compute_nexthop_cost(
        junos_route, NextHopInterface(interface="xe-0/0/1.1", ip="10.12.1.1")
    ) == [("next_hop_int", 5.0)]
    assert _compute_nexthop_cost(
        junos_route, NextHopInterface(interface="xe-0/0/1.0", ip="10.12.1.2")
    ) == [("next_hop_ip", 1.0)]


def test_nexthop_cost_ospf_routes() -> None:
    """Test next-hop costs for different types of interface next-hop routes."""
    junos_route = JunosMainRibRoute(
        vrf="default",
        network="1.1.1.1/32",
        protocol="OSPF",
        admin=10,
        metric=2,
        next_hop_ip="2.2.2.2",
        next_hop_int="xe-0/0/1.0",
        nh_type=None,
        active=True,
    )
    # next-hop interface matches
    assert (
        _compute_nexthop_cost(
            junos_route, NextHopInterface(interface="xe-0/0/1.0", ip="2.2.2.2")
        )
        == []
    )

    # next-hop interface does not match
    assert _compute_nexthop_cost(
        junos_route, NextHopInterface(interface="xe-0/0/1.1", ip="2.2.2.2")
    ) == [("next_hop_int", 5.0)]


def test_nexthop_cost_discard() -> None:
    """Test next-hop costs for null routes."""
    junos_route = JunosMainRibRoute(
        vrf="default",
        network="0.0.0.0/0",
        protocol="Static",
        admin=5,
        metric=0,
        next_hop_ip=None,
        next_hop_int=None,
        nh_type="Discard",
        active=True,
    )
    # Batfish null routes are compatible with junos null routes
    assert _compute_nexthop_cost(junos_route, NextHopDiscard()) == []
    # Not a null route -> incompatible
    assert _compute_nexthop_cost(
        junos_route, NextHopInterface(interface="xe-0/1/0.0")
    ) == [("next_hop", 10.0)]


def test_nexthop_cost_reject() -> None:
    """Test next-hop costs for null routes."""
    junos_route = JunosMainRibRoute(
        vrf="default",
        network="0.0.0.0/0",
        protocol="Aggregate",
        admin=5,
        metric=0,
        next_hop_ip=None,
        next_hop_int=None,
        nh_type="Reject",
        active=True,
    )

    # Batfish null aggregates are compatible with junos null routes
    assert _compute_nexthop_cost(junos_route, NextHopDiscard()) == []
    # Not a null route -> incompatible
    assert _compute_nexthop_cost(
        junos_route, NextHopInterface(interface="xe-0/1/0.0")
    ) == [("next_hop", 10.0)]


def test_protocol_cost() -> None:
    junos_static = JunosMainRibRoute(
        vrf="default",
        network="0.0.0.0/0",
        protocol="Static",
        admin=5,
        metric=0,
        next_hop_ip=None,
        next_hop_int=None,
        nh_type="Discard",
        active=True,
    )
    bf_static = MainRibRoute(
        network="0.0.0.0/0",
        protocol="static",
        next_hop=NextHopDiscard(),
        admin=5,
        metric=0,
        tag=0,
        vrf="default",
    )

    # Static and static work
    assert _compute_protocol_cost(junos_static, bf_static) == []
    # Static and not static doesn't
    assert _compute_protocol_cost(
        junos_static, attr.evolve(bf_static, protocol="ospf")
    ) == [("protocol", math.inf)]

    # An OSPFv3 ipv4-unicast realm route matches Batfish's OSPF routes
    junos_ospf3 = attr.evolve(junos_static, protocol="OSPF3")
    assert (
        _compute_protocol_cost(junos_ospf3, attr.evolve(bf_static, protocol="ospf"))
        == []
    )
    assert _compute_protocol_cost(junos_ospf3, bf_static) == [("protocol", math.inf)]

    # IS-IS matches Batfish's IS-IS route types, at either level
    junos_isis = attr.evolve(junos_static, protocol="IS-IS")
    for bf_protocol in ("isisL1", "isisL2", "isisEL1", "isisEL2"):
        assert (
            _compute_protocol_cost(
                junos_isis, attr.evolve(bf_static, protocol=bf_protocol)
            )
            == []
        )
    assert _compute_protocol_cost(junos_isis, bf_static) == [("protocol", math.inf)]

    # Direct and connected work
    junos_direct = attr.evolve(junos_static, protocol="Direct")
    assert (
        _compute_protocol_cost(
            junos_direct, attr.evolve(bf_static, protocol="connected")
        )
        == []
    )
    # Direct and static doesn't
    assert _compute_protocol_cost(junos_direct, bf_static) == [("protocol", math.inf)]

    # Local and Local work
    junos_local = attr.evolve(junos_static, protocol="Local")
    assert (
        _compute_protocol_cost(junos_local, attr.evolve(bf_static, protocol="local"))
        == []
    )
    # Local and static doesn't
    assert _compute_protocol_cost(junos_local, bf_static) == [("protocol", math.inf)]

    # Aggregate and aggregate work
    junos_aggregate = attr.evolve(junos_static, protocol="Aggregate")
    assert (
        _compute_protocol_cost(
            junos_aggregate, attr.evolve(bf_static, protocol="aggregate")
        )
        == []
    )
    # Aggregate and static doesn't
    assert _compute_protocol_cost(junos_aggregate, bf_static) == [
        ("protocol", math.inf)
    ]

    # BGP and bgp/ibgp
    junos_bgp = attr.evolve(junos_static, protocol="BGP")
    assert (
        _compute_protocol_cost(junos_bgp, attr.evolve(bf_static, protocol="bgp")) == []
    )
    assert (
        _compute_protocol_cost(junos_bgp, attr.evolve(bf_static, protocol="ibgp")) == []
    )
    # BGP and static doesn't
    assert _compute_protocol_cost(junos_bgp, bf_static) == [("protocol", math.inf)]

    # OSPF and ospf*
    junos_ospf = attr.evolve(junos_static, protocol="OSPF")
    assert (
        _compute_protocol_cost(junos_ospf, attr.evolve(bf_static, protocol="ospf"))
        == []
    )
    assert (
        _compute_protocol_cost(junos_ospf, attr.evolve(bf_static, protocol="ospfIA"))
        == []
    )
    assert (
        _compute_protocol_cost(junos_ospf, attr.evolve(bf_static, protocol="ospfIS"))
        == []
    )
    assert (
        _compute_protocol_cost(junos_ospf, attr.evolve(bf_static, protocol="ospfE1"))
        == []
    )
    assert (
        _compute_protocol_cost(junos_ospf, attr.evolve(bf_static, protocol="ospfE2"))
        == []
    )
    # OSPF and static doesn't
    assert _compute_protocol_cost(junos_ospf, bf_static) == [("protocol", math.inf)]


def test_get_interface_runtime_date() -> None:
    interfaces = [
        JunosInterface(
            name="gr-0/0/0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=_to_bandwidth("800mbps"),
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Physical interface",
        ),
        JunosInterface(
            name="bme0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu=2000,
            interface_type="Physical interface",
        ),
        JunosInterface(
            name="bme0.0",
            state=JunosInterfaceState(admin=True, line=None),
            speed=None,
            bandwidth=_to_bandwidth("1000mbps"),
            mtu=1986,
            interface_type="Logical interface",
        ),
    ]
    assert JunosValidator.get_interface_runtime_data(interfaces) == {
        "gr-0/0/0": InterfaceRuntimeData(bandwidth=None, lineUp=True, speed=800000000),
        "bme0": InterfaceRuntimeData(bandwidth=None, lineUp=True, speed=None),
        "bme0.0": InterfaceRuntimeData(bandwidth=1000000000, lineUp=None, speed=None),
    }


def test_compare_all_bgp_routes_equal() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            origin_protocol="BGP",
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            local_preference=100,
            as_path=(1, 2),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1 2",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert failures == {}


def test_compare_all_bgp_routes_mismatch_metric() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            origin_protocol="bgp",
            preference=170,
            metric=10,
            local_preference=100,
            as_path=(1, 2),
            origin_type="E",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1 2",
            origin_protocol="bgp",
            origin_type="egp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: metric" in value


def test_compare_all_bgp_routes_mismatch_local_pref() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            origin_protocol="bgp",
            metric=0,
            local_preference=0,
            as_path=(1, 2),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1 2",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: local_preference" in value


def test_compare_all_bgp_routes_mismatch_local_as_path() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            local_preference=100,
            origin_protocol="bgp",
            as_path=(1,),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1 2",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: as_path" in value


def test_compare_all_bgp_routes_mismatch_origin_protocol() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            local_preference=100,
            origin_protocol="connected",
            as_path=(1,),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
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
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: origin_protocol" in value


def test_compare_all_bgp_routes_mismatch_origin_type() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            local_preference=100,
            origin_protocol="bgp",
            as_path=(1,),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1",
            origin_protocol="bgp",
            origin_type="incomplete",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: origin_type" in value


def test_compare_all_bgp_routes_extra() -> None:
    expected_routes = []
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="1 2",
            origin_protocol="bgp",
            origin_type="type",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    assert next(iter(failures)).startswith("Batfish only: ")


def test_canonicalize_community_well_known() -> None:
    assert _canonicalize_community("no-export") == "65535:65281"
    assert _canonicalize_community("no-advertise") == "65535:65282"
    assert _canonicalize_community("no-export-subconfed") == "65535:65283"
    # Numeric form already canonical.
    assert _canonicalize_community("65535:65281") == "65535:65281"


def test_canonicalize_community_passthrough() -> None:
    # Standard and large communities pass through unchanged; Junos and
    # Batfish print them identically.
    assert _canonicalize_community("65001:100") == "65001:100"
    assert _canonicalize_community("large:65001:1:1") == "large:65001:1:1"


def test_canonicalize_community_site_of_origin() -> None:
    # Batfish prints site of origin as "(type << 8 | 0x03):GA:LA".
    assert _canonicalize_community("origin:65001:300") == "3:65001:300"
    assert _canonicalize_community("origin:655360L:300") == "515:655360L:300"
    assert _canonicalize_community("origin:1.2.3.4:300") == "259:16909060L:300"


def test_canonicalize_community_ip_route_target() -> None:
    # An IPv4-address global admin is type 0x01; Batfish prints the address
    # as its 32-bit integer with an L suffix.
    assert _canonicalize_community("target:1.2.3.4:100") == "258:16909060L:100"


def test_canonicalize_community_route_target() -> None:
    # Junos prints route targets with the "target" keyword; Batfish prints
    # them as "(type << 8 | 0x02):GA:LA". A 2-byte-AS global admin uses type
    # 0x00 -> 2; a 4-byte-AS global admin (L suffix or value > 0xFFFF) uses
    # type 0x02 -> 514.
    assert _canonicalize_community("target:65000:36867") == "2:65000:36867"
    assert _canonicalize_community("target:672277L:36867") == "514:672277L:36867"
    assert _canonicalize_community("target:65001:200") == "2:65001:200"
    # A bare 4-byte global admin (no L) is also the 4-byte-AS form.
    assert _canonicalize_community("target:100000:1") == "514:100000:1"


def test_canonicalize_community_unknown_symbolic_raises() -> None:
    import pytest

    with pytest.raises(ValueError, match="Unrecognized symbolic community"):
        _canonicalize_community("frobnicate")


def test_snapshot_has_communities() -> None:
    base = JunosBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip="2.2.2.2",
        next_hop_int="iface",
        preference=170,
        metric=0,
        origin_protocol="bgp",
        local_preference=100,
        as_path=(1,),
        origin_type="I",
    )
    assert not _snapshot_has_communities([])
    assert not _snapshot_has_communities([base])
    assert _snapshot_has_communities([attr.evolve(base, communities=("65001:100",))])


def test_compare_all_bgp_routes_mismatch_communities() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            origin_protocol="bgp",
            local_preference=100,
            as_path=(1,),
            origin_type="I",
            communities=("65001:100", "65001:200"),
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=("65001:100",),
            local_preference=100,
            as_path="1",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    value = next(iter(failures.values()))
    assert "differs: communities" in value


def test_compare_all_bgp_routes_communities_well_known_match() -> None:
    # Junos prints "no-export" symbolically; Batfish emits the numeric form.
    # Canonicalization should make them equal.
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            origin_protocol="bgp",
            local_preference=100,
            as_path=(1,),
            origin_type="I",
            communities=("no-export",),
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=("65535:65281",),
            local_preference=100,
            as_path="1",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert failures == {}


def test_compare_all_bgp_routes_skips_communities_on_brief_snapshot() -> None:
    # When no real route has communities (brief-form snapshot), Batfish-side
    # communities should not produce a failure.
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            origin_protocol="bgp",
            local_preference=100,
            as_path=(1,),
            origin_type="I",
        )
    ]
    bf_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
            protocol="bgp",
            metric=0,
            communities=("65001:100",),
            local_preference=100,
            as_path="1",
            origin_protocol="bgp",
            origin_type="igp",
            tag=0,
        )
    ]
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert failures == {}


def test_bgp_routes_cost_communities_order_invariant() -> None:
    real = JunosBgpRoute(
        vrf="vrf",
        network="1.1.1.0/24",
        is_active=True,
        next_hop_ip="2.2.2.2",
        next_hop_int="iface",
        preference=170,
        metric=0,
        origin_protocol="bgp",
        local_preference=100,
        as_path=(1,),
        origin_type="I",
        communities=("65001:100", "65001:200"),
    )
    bf = BgpRibRoute(
        weight=0,
        vrf="vrf",
        network="1.1.1.0/24",
        next_hop=NextHopInterface(interface="iface", ip="2.2.2.2"),
        protocol="bgp",
        metric=0,
        communities=("65001:200", "65001:100"),
        local_preference=100,
        as_path="1",
        origin_protocol="bgp",
        origin_type="igp",
        tag=0,
    )
    assert _bgp_routes_cost(real, bf, compare_communities=True) == []


def _vrf_ibgp_route(next_hop: NextHop) -> BgpRibRoute:
    return BgpRibRoute(
        weight=0,
        vrf="KNOB",
        network="203.0.113.0/24",
        next_hop=next_hop,
        protocol="ibgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path="",
        origin_protocol="ibgp",
        origin_type="incomplete",
        tag=0,
    )


def test_validate_bgp_rib_routes_vrf_ibgp_session_route_not_filtered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An iBGP route learned from a session in a non-default VRF is compared."""
    validator = JunosValidator("")
    monkeypatch.setattr(validator, "_parse_bgp_routes", lambda: [])
    failures = validator.validate_bgp_rib_routes(
        [_vrf_ibgp_route(NextHopIp(ip="10.0.11.1"))]
    )
    assert len(failures) == 1
    assert next(iter(failures)).startswith("Batfish only: ")


def test_validate_bgp_rib_routes_vrf_evpn_route_filtered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An EVPN-leaked iBGP route (VTEP next hop) is not shown by the device."""
    validator = JunosValidator("")
    monkeypatch.setattr(validator, "_parse_bgp_routes", lambda: [])
    failures = validator.validate_bgp_rib_routes(
        [_vrf_ibgp_route(NextHopVtep(vni=50000, vtep="172.16.0.100"))]
    )
    assert failures == {}


def test_validate_bgp_rib_routes_vrf_local_static_route_filtered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A VRF static route Batfish originates into BGP is not shown by the device.

    Batfish redistributes a routing instance's static routes into its BGP RIB
    to originate EVPN type 5 routes; Junos shows them only as Static.
    """
    validator = JunosValidator("")
    monkeypatch.setattr(validator, "_parse_bgp_routes", lambda: [])
    local_static = attr.evolve(
        _vrf_ibgp_route(NextHopDiscard()),
        protocol="bgp",
        origin_protocol="static",
        origin_type="igp",
    )
    assert validator.validate_bgp_rib_routes([local_static]) == {}


def test_validate_bgp_rib_routes_default_vrf_local_static_route_not_filtered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In the default VRF a locally originated static route is still compared."""
    validator = JunosValidator("")
    monkeypatch.setattr(validator, "_parse_bgp_routes", lambda: [])
    local_static = attr.evolve(
        _vrf_ibgp_route(NextHopDiscard()),
        vrf="default",
        protocol="bgp",
        origin_protocol="static",
        origin_type="igp",
    )
    failures = validator.validate_bgp_rib_routes([local_static])
    assert len(failures) == 1


def test_compare_all_bgp_routes_missing() -> None:
    expected_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            is_active=True,
            next_hop_ip="2.2.2.2",
            next_hop_int="iface",
            preference=170,
            metric=0,
            origin_protocol="bgp",
            local_preference=100,
            as_path=(1,),
            origin_type="I",
        )
    ]
    bf_routes = []
    failures = JunosValidator("")._compare_all_bgp_routes(expected_routes, bf_routes)
    assert len(failures) == 1
    assert next(iter(failures)).startswith("Device only: ")


def test_exclude_iface() -> None:
    # the untagged control unit Junos adds to a `vlan-tagging` interface
    assert JunosValidator("")._exclude_iface("ge-0/0/1.32767", set()) is True
    assert JunosValidator("")._exclude_iface("ge-0/0/1.30", set()) is False
    # the pseudo interfaces vSRX 21.3 reports with no configuration
    for name in ("lsq-0/0/0", "ppd0", "ppe0", "vlan", "lo0.32768"):
        assert JunosValidator("")._exclude_iface(name, set()) is True
    assert JunosValidator("")._exclude_iface("lo0", {"lo0.32768"}) is True
    assert JunosValidator("")._exclude_iface("vlan.100", set()) is False
    # test iface with `16386` is being included
    iface_name = "em10"
    missing_in_batfish = {
        "bme0.0",
        "lsi",
        "bme0",
        "xe-0/0/1.16386",
        "dsc",
        "esi",
        "pime",
        "xe-0/0/3",
        "em5",
        "em6",
        "em7",
        "xe-0/0/11.16386",
        "vme",
        "pfe-0/0/0",
        "gr-0/0/0",
        "xe-0/0/11",
        "em4",
        "xe-0/0/5",
        "xe-0/0/4.16386",
        "lo0.16385",
        "xe-0/0/10.16386",
        "pfe-0/0/0.16383",
        "em2",
        "pimd",
        "pfh-0/0/0",
        "xe-0/0/6",
        "jsrv",
        "cbp0",
        "xe-0/0/7.16386",
        "em3",
        "xe-0/0/6.16386",
        "xe-0/0/9.16386",
        "pip0",
        "xe-0/0/10",
        "gre",
        "xe-0/0/9",
        "irb",
        "tap",
        "xe-0/0/1",
        "em4.32768",
        "vtep",
        "xe-0/0/8.16386",
        "pfh-0/0/0.16384",
        "xe-0/0/8",
        "xe-0/0/5.16386",
        "ipip",
        "xe-0/0/3.16386",
        "jsrv.1",
        "pfh-0/0/0.16383",
        "mtun",
        "xe-0/0/7",
        "em2.32768",
        "xe-0/0/2",
        "xe-0/0/2.16386",
        "xe-0/0/4",
    }
    result = JunosValidator("")._exclude_iface(iface_name, missing_in_batfish)
    assert result is True

    iface_name = "gr-0/0/0"
    missing_in_batfish = {
        "bme0.0",
        "lsi",
        "bme0",
        "xe-0/0/1.16386",
        "dsc",
        "esi",
        "pime",
        "xe-0/0/3",
        "em5",
        "em6",
        "em7",
        "xe-0/0/11.16386",
        "vme",
        "pfe-0/0/0",
        "gr-0/0/0",
        "xe-0/0/11",
        "em4",
        "xe-0/0/5",
        "xe-0/0/4.16386",
        "lo0.16385",
        "xe-0/0/10.16386",
        "pfe-0/0/0.16383",
        "em2",
        "pimd",
        "pfh-0/0/0",
        "xe-0/0/6",
        "jsrv",
        "cbp0",
        "xe-0/0/7.16386",
        "em3",
        "xe-0/0/6.16386",
        "xe-0/0/9.16386",
        "pip0",
        "xe-0/0/10",
        "gre",
        "xe-0/0/9",
        "irb",
        "tap",
        "xe-0/0/1",
        "em4.32768",
        "vtep",
        "xe-0/0/8.16386",
        "pfh-0/0/0.16384",
        "xe-0/0/8",
        "xe-0/0/5.16386",
        "ipip",
        "xe-0/0/3.16386",
        "jsrv.1",
        "pfh-0/0/0.16383",
        "mtun",
        "xe-0/0/7",
        "em2.32768",
        "xe-0/0/2",
        "xe-0/0/2.16386",
        "xe-0/0/4",
    }
    result = JunosValidator("")._exclude_iface(iface_name, missing_in_batfish)
    assert result is True

    iface_name = "xe-0/0/8.16386"
    missing_in_batfish = {
        "bme0.0",
        "lsi",
        "bme0",
        "xe-0/0/1.16386",
        "dsc",
        "esi",
        "pime",
        "xe-0/0/3",
        "em5",
        "em6",
        "em7",
        "xe-0/0/11.16386",
        "vme",
        "pfe-0/0/0",
        "gr-0/0/0",
        "xe-0/0/11",
        "em4",
        "xe-0/0/5",
        "xe-0/0/4.16386",
        "lo0.16385",
        "xe-0/0/10.16386",
        "pfe-0/0/0.16383",
        "em2",
        "pimd",
        "pfh-0/0/0",
        "xe-0/0/6",
        "jsrv",
        "cbp0",
        "xe-0/0/7.16386",
        "em3",
        "xe-0/0/6.16386",
        "xe-0/0/9.16386",
        "pip0",
        "xe-0/0/10",
        "gre",
        "xe-0/0/9",
        "irb",
        "tap",
        "xe-0/0/1",
        "em4.32768",
        "vtep",
        "xe-0/0/8.16386",
        "pfh-0/0/0.16384",
        "xe-0/0/8",
        "xe-0/0/5.16386",
        "ipip",
        "xe-0/0/3.16386",
        "jsrv.1",
        "pfh-0/0/0.16383",
        "mtun",
        "xe-0/0/7",
        "em2.32768",
        "xe-0/0/2",
        "xe-0/0/2.16386",
        "xe-0/0/4",
    }
    result = JunosValidator("")._exclude_iface(iface_name, missing_in_batfish)
    assert result is True

    iface_name = "xe-0/0/8.0"
    missing_in_batfish = {
        "bme0.0",
        "lsi",
        "bme0",
        "xe-0/0/1.16386",
        "dsc",
        "esi",
        "pime",
        "xe-0/0/3",
        "em5",
        "em6",
        "em7",
        "xe-0/0/11.16386",
        "vme",
        "pfe-0/0/0",
        "gr-0/0/0",
        "xe-0/0/11",
        "em4",
        "xe-0/0/5",
        "xe-0/0/4.16386",
        "lo0.16385",
        "xe-0/0/10.16386",
        "pfe-0/0/0.16383",
        "em2",
        "pimd",
        "pfh-0/0/0",
        "xe-0/0/6",
        "jsrv",
        "cbp0",
        "xe-0/0/7.16386",
        "em3",
        "xe-0/0/6.16386",
        "xe-0/0/9.16386",
        "pip0",
        "xe-0/0/10",
        "gre",
        "xe-0/0/9",
        "irb",
        "tap",
        "xe-0/0/1",
        "em4.32768",
        "vtep",
        "xe-0/0/8.16386",
        "pfh-0/0/0.16384",
        "xe-0/0/8",
        "xe-0/0/5.16386",
        "ipip",
        "xe-0/0/3.16386",
        "jsrv.1",
        "pfh-0/0/0.16383",
        "mtun",
        "xe-0/0/7",
        "em2.32768",
        "xe-0/0/2",
        "xe-0/0/2.16386",
        "xe-0/0/4",
    }
    result = JunosValidator("")._exclude_iface(iface_name, missing_in_batfish)
    assert result is False


def test_compare_interfaces_no_diff() -> None:
    real_iface = JunosInterface(
        name="xe-0/0/0.0",
        state=JunosInterfaceState(admin=True, line=True),
        speed=int(1e10),
        bandwidth=None,
        mtu=1514,
        interface_type="Logical interface",
    )
    bf_iface = InterfaceProperties(
        name="xe-0/0/0.0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e10),
        description=None,
        native_vlan=None,
        mtu=1514,
        speed=int(1e10),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    result = JunosValidator("")._compare_interfaces(real_iface, bf_iface)
    assert result == {}


def test_compare_interfaces_iface_state_mismatch() -> None:
    real_iface = JunosInterface(
        name="xe-0/0/0.0",
        state=JunosInterfaceState(admin=False, line=False),
        speed=int(1e10),
        bandwidth=None,
        mtu=1515,
        interface_type="Logical interface",
    )
    bf_iface = InterfaceProperties(
        name="xe-0/0/0.0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e10),
        description=None,
        native_vlan=None,
        mtu=1514,
        speed=int(1e10),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    result = JunosValidator("")._compare_interfaces(real_iface, bf_iface)
    assert result == {
        "active": "Batfish: True, JUNOS: admin=False line=False",
    }


def test_compare_interfaces_bw_mismatch() -> None:
    real_iface = JunosInterface(
        name="xe-0/0/0.0",
        state=JunosInterfaceState(admin=True, line=True),
        speed=int(1e1),
        bandwidth=None,
        mtu=1515,
        interface_type="Logical interface",
    )
    bf_iface = InterfaceProperties(
        name="xe-0/0/0.0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e10),
        description=None,
        native_vlan=None,
        mtu=1514,
        speed=int(1e10),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    result = JunosValidator("")._compare_interfaces(real_iface, bf_iface)
    assert result == {"bandwidth": "Batfish: 10000000000, JUNOS: 10"}


def test_compare_interfaces_skip_lo0_bw_check_only() -> None:
    # skip bw check for lo0
    real_iface = JunosInterface(
        name="lo0.0",
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=None,
        mtu="Unlimited",
        interface_type="Logical interface",
    )
    bf_iface = InterfaceProperties(
        name="lo0.0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e12),
        description=None,
        native_vlan=None,
        mtu=1514,
        speed=int(1e12),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    result = JunosValidator("")._compare_interfaces(real_iface, bf_iface)
    assert result == {}

    # don't skip other checks for lo0
    real_iface = JunosInterface(
        name="lo0.0",
        state=JunosInterfaceState(admin=False, line=False),
        speed=None,
        bandwidth=None,
        mtu="Unlimited",
        interface_type="Logical interface",
    )
    bf_iface = InterfaceProperties(
        name="lo0.0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e12),
        description=None,
        native_vlan=None,
        mtu=1514,
        speed=int(1e12),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    result = JunosValidator("")._compare_interfaces(real_iface, bf_iface)
    assert result == {"active": "Batfish: True, JUNOS: admin=False line=False"}


def test_compare_routes_skip_inactive_route_bgprib() -> None:
    # Check inactive routes coming from real device is being skipped
    junos_bgp_routes = [
        JunosBgpRoute(
            vrf="vrf",
            network="192.168.123.2/32",
            is_active=True,
            origin_protocol="BGP",
            next_hop_ip="10.12.1.2",
            next_hop_int="xe-0/0/1.0",
            preference=170,
            metric=0,
            local_preference=100,
            as_path=(65001, 65002),
            origin_type="E",
        ),
        JunosBgpRoute(
            vrf="vrf",
            network="192.168.123.2/32",
            is_active=False,
            origin_protocol="BGP",
            next_hop_ip="10.12.2.2",
            next_hop_int="xe-0/0/2.0",
            preference=170,
            metric=0,
            local_preference=100,
            as_path=(65001, 65002),
            origin_type="E",
        ),
    ]
    bf_bgp_routes = [
        BgpRibRoute(
            weight=0,
            vrf="vrf",
            network="192.168.123.2/32",
            next_hop=NextHopInterface(interface="xe-0/0/1.0", ip="10.12.1.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="65001 65002",
            origin_protocol="bgp",
            origin_type="egp",
            tag=0,
        )
    ]

    result = JunosValidator("")._compare_all_bgp_routes(junos_bgp_routes, bf_bgp_routes)
    assert result == {}


def test_compare_routes_batfish_inactive_route_bgprib() -> None:
    # Batfish reports BGP-best even when the route is inactive in the main
    # RIB, so matching routes (even when device-side inactive) do not flag.
    junos_bgp_routes = [
        JunosBgpRoute(
            vrf="default",
            network="192.168.123.2/32",
            is_active=False,
            origin_protocol="BGP",
            next_hop_ip="10.12.2.2",
            next_hop_int="xe-0/0/2.0",
            preference=170,
            metric=0,
            local_preference=100,
            as_path=(65001, 65002),
            origin_type="?",
        )
    ]
    bf_bgp_routes = [
        BgpRibRoute(
            weight=0,
            vrf="default",
            network="192.168.123.2/32",
            next_hop=NextHopInterface(interface="xe=0/0/2.0", ip="10.12.2.2"),
            protocol="bgp",
            metric=0,
            communities=(),
            local_preference=100,
            as_path="65001 65002",
            origin_protocol="bgp",
            origin_type="incomplete",
            tag=0,
        )
    ]

    result = JunosValidator("")._compare_all_bgp_routes(junos_bgp_routes, bf_bgp_routes)
    assert result == {}


def test_filter_route() -> None:
    assert filter_route(
        JunosMainRibRoute(
            network="224.0.0.5/32",
            protocol="local",
            next_hop_ip=None,
            next_hop_int="iface",
            admin=0,
            metric=0,
            vrf="default",
            nh_type="MultiRecv",
            active=True,
        )
    )

    # /31 to em0.0 is dropped since Batfish deactivates the interface
    assert filter_route(
        JunosMainRibRoute(
            network="10.150.0.100/31",
            protocol="local",
            next_hop_ip=None,
            next_hop_int="em0.0",
            admin=0,
            metric=0,
            vrf="default",
            nh_type="local",
            active=True,
        )
    )

    # All em0 routes are now filtered (Batfish deactivates mgmt interfaces)
    assert filter_route(
        JunosMainRibRoute(
            network="10.150.0.100/32",
            protocol="local",
            next_hop_ip=None,
            next_hop_int="em0.0",
            admin=0,
            metric=0,
            vrf="default",
            nh_type="local",
            active=True,
        )
    )

    assert filter_route(
        JunosMainRibRoute(
            network="1.1.1.1/32",
            protocol="BGP",
            next_hop_ip="1.1.1.2",
            next_hop_int="iface",
            admin=1,
            metric=2,
            vrf="vrf",
            nh_type=None,
            active=False,
        )
    )

    assert not (
        filter_route(
            JunosMainRibRoute(
                network="1.1.1.1/32",
                protocol="BGP",
                next_hop_ip="1.1.1.2",
                next_hop_int="iface",
                admin=1,
                metric=2,
                vrf="vrf",
                nh_type=None,
                active=True,
            )
        )
    )


def test_filter_route_multipath() -> None:
    """Multipath ECMP resolution entries should be filtered."""
    assert filter_route(
        JunosMainRibRoute(
            network="10.99.0.0/31",
            protocol="Multipath",
            next_hop_ip="172.16.254.1",
            next_hop_int="ge-0/0/1.0",
            admin=255,
            metric=0,
            vrf="TENANT-A",
            nh_type=None,
            active=True,
        )
    )


def test_filter_route_fxp0() -> None:
    """fxp0 management interface routes should be filtered, like em0."""
    assert filter_route(
        JunosMainRibRoute(
            network="10.0.0.15/32",
            protocol="Local",
            next_hop_ip=None,
            next_hop_int="fxp0.0",
            admin=0,
            metric=None,
            vrf="default",
            nh_type=None,
            active=True,
        )
    )
    assert filter_route(
        JunosMainRibRoute(
            network="10.0.0.0/24",
            protocol="Direct",
            next_hop_ip=None,
            next_hop_int="fxp0.0",
            admin=0,
            metric=None,
            vrf="default",
            nh_type=None,
            active=True,
        )
    )


def test_filter_route_mgmt_junos_vrf() -> None:
    """Routes in mgmt_junos VRF should be filtered."""
    assert filter_route(
        JunosMainRibRoute(
            network="0.0.0.0/0",
            protocol="Static",
            next_hop_ip="10.0.0.2",
            next_hop_int=None,
            admin=5,
            metric=None,
            vrf="mgmt_junos",
            nh_type=None,
            active=True,
        )
    )


def test_exclude_iface_tunnel_services() -> None:
    """A tunnel-services PIC creates these interfaces with no configuration."""
    # junos_logical_tunnel_peer_unit: vJunos-router's tunnel port is 0/0/10.
    for prefix in ("ip", "mt", "pd", "pe", "ud", "ut", "vt"):
        assert JunosValidator._exclude_iface(f"{prefix}-0/0/10", set())


def test_exclude_iface_fxp() -> None:
    """fxp management interfaces should be excluded."""
    assert JunosValidator._exclude_iface("fxp0", set())
    assert JunosValidator._exclude_iface("fxp0.0", set())


def test_compare_interfaces_mgmt_fxp() -> None:
    """fxp management interfaces should skip active and bandwidth checks."""
    real = JunosInterface(
        name="fxp0",
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=10000000000,
        mtu=1514,
        interface_type="Physical interface",
    )
    batfish = InterfaceProperties(
        name="fxp0",
        active=False,
        all_prefixes=["10.254.4.1/16"],
        allowed_vlans=None,
        bandwidth=1000000000000.0,
        description=None,
        mtu=1514,
        speed=1000000000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    diff = JunosValidator._compare_interfaces(real, batfish)
    assert diff == {}


def test_compare_interfaces_irb_vni_backed_skips_active() -> None:
    """IRB with VNI backing: skip active mismatch (pre-dataplane)."""
    real = JunosInterface(
        name="irb.200",
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=None,
        mtu=1514,
        interface_type="Logical interface",
    )
    batfish = InterfaceProperties(
        name="irb.200",
        active=False,
        all_prefixes=["172.16.200.1/24"],
        allowed_vlans=None,
        bandwidth=0,
        description=None,
        mtu=1514,
        speed=0,
        switchport=False,
        switchport_mode=None,
        vrf="TENANT-A",
    )
    diff = JunosValidator._compare_interfaces(real, batfish, vni_ifaces={"irb.200"})
    assert "active" not in diff


def test_compare_interfaces_irb_no_vni_reports_active() -> None:
    """IRB without VNI backing: report active mismatch."""
    real = JunosInterface(
        name="irb.200",
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=None,
        mtu=1514,
        interface_type="Logical interface",
    )
    batfish = InterfaceProperties(
        name="irb.200",
        active=False,
        all_prefixes=["172.16.200.1/24"],
        allowed_vlans=None,
        bandwidth=0,
        description=None,
        mtu=1514,
        speed=0,
        switchport=False,
        switchport_mode=None,
        vrf="TENANT-A",
    )
    diff = JunosValidator._compare_interfaces(real, batfish, vni_ifaces=set())
    assert "active" in diff


def test_compare_interfaces_irb_vni_backed_both_active_no_skip() -> None:
    """IRB with VNI backing but both agree active: no special handling needed."""
    real = JunosInterface(
        name="irb.200",
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=None,
        mtu=1514,
        interface_type="Logical interface",
    )
    batfish = InterfaceProperties(
        name="irb.200",
        active=True,
        all_prefixes=["172.16.200.1/24"],
        allowed_vlans=None,
        bandwidth=0,
        description=None,
        mtu=1514,
        speed=0,
        switchport=False,
        switchport_mode=None,
        vrf="TENANT-A",
    )
    diff = JunosValidator._compare_interfaces(real, batfish, vni_ifaces={"irb.200"})
    assert "active" not in diff


def test_is_local_discard_host_route() -> None:
    """Local /32 discard routes should be filtered (deactivated interfaces)."""
    from lab_validation.validators.JunosValidator import _is_local_discard_host_route

    # Should filter: local /32 discard
    assert _is_local_discard_host_route(
        MainRibRoute(
            vrf="default",
            network="10.254.4.1/32",
            next_hop=NextHopDiscard(),
            protocol="local",
            metric=0,
            admin=0,
            tag=None,
        )
    )

    # Should NOT filter: not /32
    assert not _is_local_discard_host_route(
        MainRibRoute(
            vrf="default",
            network="10.254.4.0/24",
            next_hop=NextHopDiscard(),
            protocol="local",
            metric=0,
            admin=0,
            tag=None,
        )
    )

    # Should NOT filter: not local protocol
    assert not _is_local_discard_host_route(
        MainRibRoute(
            vrf="default",
            network="10.254.4.1/32",
            next_hop=NextHopDiscard(),
            protocol="static",
            metric=0,
            admin=5,
            tag=None,
        )
    )

    # Should NOT filter: not NextHopDiscard
    assert not _is_local_discard_host_route(
        MainRibRoute(
            vrf="default",
            network="10.254.4.1/32",
            next_hop=NextHopInterface(interface="fxp0.0"),
            protocol="local",
            metric=0,
            admin=0,
            tag=None,
        )
    )


def _make_real_evpn_route(**kwargs: object) -> JunosEvpnRoute:
    """Helper: builds a JunosEvpnRoute with sensible defaults from the
    junos_evpn_type5 lab (node1-1 bgp.evpn.0 table).
    """
    defaults = dict(
        network="192.168.99.0/24",
        route_distinguisher="172.16.0.100:10000",
        vrf="default",
        protocol="BGP",
        next_hop_ip="172.16.254.1",
        next_hop_int="ge-0/0/1.0",
        active=True,
        admin=170,
        local_preference=100,
        as_path=(65100, 65200),
        origin_type="I",
    )
    defaults.update(kwargs)
    return JunosEvpnRoute(**defaults)


def _make_bf_evpn_route(**kwargs: object) -> EvpnRibRoute:
    """Helper: builds an EvpnRibRoute with sensible defaults matching
    the real route above.
    """
    defaults = dict(
        vrf="default",
        network="192.168.99.0/24",
        route_distinguisher="172.16.0.100:10000",
        next_hop=NextHopIp(ip="172.16.0.100"),
        protocol="bgp",
        as_path="65100 65200",
        metric=0,
        local_preference=100,
        communities=(),
        origin_protocol="bgp",
        origin_type="igp",
        tag=0,
    )
    defaults.update(kwargs)
    return EvpnRibRoute(**defaults)


def test_compare_evpn_routes_matching() -> None:
    """Matching routes with correct origin type mapping produce no failures."""
    real = [_make_real_evpn_route()]
    bf = [_make_bf_evpn_route()]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_origin_igp() -> None:
    """Device 'I' maps to Batfish 'igp'."""
    real = [_make_real_evpn_route(origin_type="I")]
    bf = [_make_bf_evpn_route(origin_type="igp")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_origin_egp() -> None:
    """Device 'E' maps to Batfish 'egp'."""
    real = [_make_real_evpn_route(origin_type="E")]
    bf = [_make_bf_evpn_route(origin_type="egp")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_origin_incomplete() -> None:
    """Device '?' maps to Batfish 'incomplete'."""
    real = [_make_real_evpn_route(origin_type="?")]
    bf = [_make_bf_evpn_route(origin_type="incomplete")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_origin_mismatch() -> None:
    """Mismatched origin type produces a failure."""
    real = [_make_real_evpn_route(origin_type="I")]
    bf = [_make_bf_evpn_route(origin_type="egp")]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    assert ("172.16.0.100:10000", "192.168.99.0/24") in failures
    assert "origin_type" in failures[("172.16.0.100:10000", "192.168.99.0/24")]


def test_compare_evpn_routes_no_as_path_on_device() -> None:
    """Junos prints no AS path for a route it originates, so neither the AS
    path nor the origin of Batfish's route is compared.
    """
    real = [
        _make_real_evpn_route(
            protocol="EVPN",
            next_hop_ip=None,
            next_hop_int=None,
            local_preference=None,
            as_path=None,
            origin_type=None,
        )
    ]
    bf = [_make_bf_evpn_route(as_path="65100 65200", origin_type="igp")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_as_path_match() -> None:
    """Matching AS paths produce no failures."""
    real = [_make_real_evpn_route(as_path=(65100, 65200))]
    bf = [_make_bf_evpn_route(as_path="65100 65200")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_as_path_mismatch() -> None:
    """Mismatched AS paths produce a failure."""
    real = [_make_real_evpn_route(as_path=(65100, 65200))]
    bf = [_make_bf_evpn_route(as_path="65100 65300")]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    key = ("172.16.0.100:10000", "192.168.99.0/24")
    assert key in failures
    assert "as_path" in failures[key]


def test_compare_evpn_routes_as_path_empty() -> None:
    """Empty AS paths on both sides produce no failures."""
    real = [_make_real_evpn_route(as_path=())]
    bf = [_make_bf_evpn_route(as_path="")]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_local_preference_match() -> None:
    """Matching local preference produces no failures."""
    real = [_make_real_evpn_route(local_preference=100)]
    bf = [_make_bf_evpn_route(local_preference=100)]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_local_preference_mismatch() -> None:
    """Mismatched local preference produces a failure."""
    real = [_make_real_evpn_route(local_preference=200)]
    bf = [_make_bf_evpn_route(local_preference=100)]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    key = ("172.16.0.100:10000", "192.168.99.0/24")
    assert key in failures
    assert "local_preference" in failures[key]


def test_compare_evpn_routes_local_preference_none_skipped() -> None:
    """When device has no local_preference (e.g., route reflector), skip the check."""
    real = [_make_real_evpn_route(local_preference=None)]
    bf = [_make_bf_evpn_route(local_preference=100)]
    assert JunosValidator._compare_evpn_routes(real, bf) == {}


def test_compare_evpn_routes_missing_in_batfish() -> None:
    """Device has a route that Batfish does not."""
    real = [_make_real_evpn_route()]
    bf: list[EvpnRibRoute] = []
    failures = JunosValidator._compare_evpn_routes(real, bf)
    key = ("172.16.0.100:10000", "192.168.99.0/24")
    assert key in failures
    assert "missing" in failures[key].lower()


def test_compare_evpn_routes_extra_in_batfish() -> None:
    """Batfish has a route that the device does not."""
    real: list[JunosEvpnRoute] = []
    bf = [_make_bf_evpn_route()]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    key = ("172.16.0.100:10000", "192.168.99.0/24")
    assert key in failures
    assert "extra" in failures[key].lower()


def test_compare_evpn_routes_multiple() -> None:
    """Multiple routes: one matching, one extra in Batfish."""
    real = [_make_real_evpn_route()]
    bf = [
        _make_bf_evpn_route(),
        _make_bf_evpn_route(network="10.99.0.0/31"),
    ]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    assert ("172.16.0.100:10000", "192.168.99.0/24") not in failures
    assert ("172.16.0.100:10000", "10.99.0.0/31") in failures


def test_compare_evpn_routes_different_rd() -> None:
    """Same network from different RDs are distinct routes."""
    real = [_make_real_evpn_route(route_distinguisher="10.0.0.1:100")]
    bf = [_make_bf_evpn_route(route_distinguisher="10.0.0.2:100")]
    failures = JunosValidator._compare_evpn_routes(real, bf)
    assert ("10.0.0.1:100", "192.168.99.0/24") in failures
    assert ("10.0.0.2:100", "192.168.99.0/24") in failures


def test_validate_evpn_rib_routes_empty_batfish() -> None:
    """No Batfish EVPN routes -> skip validation (empty result)."""
    result = JunosValidator("")._compare_evpn_routes([], [])
    assert result == {}


def _evpn_validator(tmp_path: Path, networks: list[str]) -> JunosValidator:
    """A device whose bgp.evpn.0 table has a type 5 route for each network."""
    routes = [
        {
            "rt-destination": [
                {"data": f"5:172.16.0.100:10000::0::{n}::24"},
            ],
            "rt-entry": [
                {
                    "active-tag": [{"data": "*"}],
                    "protocol-name": [{"data": "EVPN"}],
                    "preference": [{"data": "170"}],
                    "as-path": [{"data": "I"}],
                    "nh": [{"to": [{"data": "10.0.0.1"}]}],
                }
            ],
        }
        for n in networks
    ]
    output = {
        "route-information": [
            {
                "route-table": [
                    {"table-name": [{"data": "bgp.evpn.0"}], "rt": routes},
                ]
            }
        ]
    }
    (tmp_path / JunosValidator.SHOW_ROUTE_FILENAME).write_text(json.dumps(output))
    return JunosValidator(tmp_path)


def test_validate_evpn_rib_routes_batfish_empty(tmp_path: Path) -> None:
    validator = _evpn_validator(tmp_path, ["192.168.99.0"])
    failures = validator.validate_evpn_rib_routes([])
    assert list(failures) == [("172.16.0.100:10000", "192.168.99.0/24")]


def test_validate_evpn_rib_routes_device_empty(tmp_path: Path) -> None:
    validator = _evpn_validator(tmp_path, [])
    failures = validator.validate_evpn_rib_routes([_make_bf_evpn_route()])
    assert list(failures) == [("172.16.0.100:10000", "192.168.99.0/24")]


def test_validate_evpn_rib_routes_both_empty(tmp_path: Path) -> None:
    assert _evpn_validator(tmp_path, []).validate_evpn_rib_routes([]) == {}


def test_validate_evpn_rib_routes_not_collected(tmp_path: Path) -> None:
    validator = JunosValidator(tmp_path)
    assert validator.validate_evpn_rib_routes([_make_bf_evpn_route()]) == {}


def _real_bgp_route(as_path: tuple[int, ...], is_ibgp: bool | None) -> JunosBgpRoute:
    return JunosBgpRoute(
        vrf="default",
        network="10.100.2.0/24",
        is_active=True,
        next_hop_ip="10.0.4.0",
        next_hop_int="ge-0/0/0.0",
        preference=170,
        metric=None,
        origin_protocol="BGP",
        local_preference=100,
        as_path=as_path,
        origin_type="I",
        is_ibgp=is_ibgp,
    )


def _bf_ibgp_route(as_path: str) -> BgpRibRoute:
    return BgpRibRoute(
        weight=0,
        vrf="default",
        network="10.100.2.0/24",
        next_hop=NextHopIp(ip="10.0.4.0"),
        protocol="ibgp",
        metric=0,
        communities=(),
        local_preference=100,
        as_path=as_path,
        origin_protocol="ibgp",
        origin_type="igp",
        tag=0,
    )


def test_bgp_routes_cost_compares_as_path_of_device_ibgp_route() -> None:
    real = _real_bgp_route((100, 65010), is_ibgp=True)
    assert _bgp_routes_cost(real, _bf_ibgp_route("100 65010")) == []
    assert _bgp_routes_cost(real, _bf_ibgp_route("65011 100 65010")) == [
        ("as_path", 1.0)
    ]


def test_bgp_routes_cost_skips_as_path_of_device_ebgp_route() -> None:
    # Overlay iBGP in Batfish, underlay eBGP on the device.
    real = _real_bgp_route((100, 65010), is_ibgp=False)
    assert _bgp_routes_cost(real, _bf_ibgp_route("65011 100 65010")) == []


def test_bgp_routes_cost_skips_as_path_when_session_type_unknown() -> None:
    # Brief form: no peer-as/local-as, so keep the overlay assumption.
    real = _real_bgp_route((100, 65010), is_ibgp=None)
    assert _bgp_routes_cost(real, _bf_ibgp_route("65011 100 65010")) == []


def test_exclude_iface_unconfigured_lo0() -> None:
    # junos_bgp_med_best_path: lo0 is not configured, so Batfish has no lo0.
    assert JunosValidator("")._exclude_iface("lo0", {"lo0", "lo0.16384", "lo0.16385"})
    # A configured unit is missing too: report lo0.
    assert not JunosValidator("")._exclude_iface("lo0", {"lo0", "lo0.0", "lo0.16384"})


@pytest.mark.parametrize(
    "bf_name,reported",
    [
        # The device lacks the port: configured, but not in the hardware.
        ("et-0/0/0", False),
        ("et-0/0/0.0", False),
        ("ge-0/0/0", False),
        ("xe-0/0/19:2", False),
        ("xe-0/0/19:2.0", False),
        # The device has the port but not the unit.
        ("xe-0/0/0.5", True),
        # Not a physical port.
        ("ae0", True),
        ("irb.10", True),
        ("lo0.5", True),
    ],
)
def test_validate_interface_properties_absent_port(
    tmp_path: Path, bf_name: str, reported: bool
) -> None:
    show = {
        "interface-information": [
            {
                "physical-interface": [
                    {
                        "name": [{"data": "xe-0/0/0"}],
                        "admin-status": [{"data": "up"}],
                        "oper-status": [{"data": "up"}],
                        "speed": [{"data": "10Gbps"}],
                    }
                ]
            }
        ]
    }
    (tmp_path / JunosValidator.SHOW_INTERFACE_FILENAME).write_text(json.dumps(show))
    real = InterfaceProperties(
        name="xe-0/0/0",
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=int(1e10),
        description=None,
        mtu=1500,
        speed=int(1e10),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    extra = attr.evolve(real, name=bf_name)

    diffs = JunosValidator(tmp_path).validate_interface_properties([real, extra], set())

    assert list(diffs) == ([bf_name] if reported else [])


def test_exclude_iface_unconfigured_lo0_unit() -> None:
    # junos_default_address_selection SW2: lo0.0 is listed without being configured.
    missing = {"lo0", "lo0.0", "lo0.16385"}
    assert JunosValidator._exclude_iface("lo0.0", missing, {"lo0.0"})
    assert JunosValidator._exclude_iface("lo0", missing, {"lo0.0"})
    # A lo0.0 with an address is configured: report it and lo0.
    assert not JunosValidator._exclude_iface("lo0.0", missing)
    assert not JunosValidator._exclude_iface("lo0", missing)


@pytest.mark.parametrize("family,reported", [("aenet", False), ("inet", True)])
def test_validate_interface_properties_lag_member_unit(
    tmp_path: Path, family: str, reported: bool
) -> None:
    # Each ae0 member lists a unit of family aenet that Batfish does not model.
    show = {
        "interface-information": [
            {
                "physical-interface": [
                    {
                        "name": [{"data": "ge-0/0/0"}],
                        "admin-status": [{"data": "up"}],
                        "oper-status": [{"data": "up"}],
                        "speed": [{"data": "1000mbps"}],
                        "logical-interface": [
                            {
                                "name": [{"data": "ge-0/0/0.0"}],
                                "if-config-flags": [{"iff-up": [{}]}],
                                "address-family": [
                                    {"address-family-name": [{"data": family}]}
                                ],
                            }
                        ],
                    }
                ]
            }
        ]
    }
    (tmp_path / JunosValidator.SHOW_INTERFACE_FILENAME).write_text(json.dumps(show))
    physical = InterfaceProperties(
        name="ge-0/0/0",
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=int(1e9),
        description=None,
        mtu=1514,
        speed=int(1e9),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )

    diffs = JunosValidator(tmp_path).validate_interface_properties([physical], set())

    assert list(diffs) == (["ge-0/0/0.0"] if reported else [])


def _bf_iface_portfast(name: str, portfast: bool | None) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=1000000000,
        description=None,
        mtu=1514,
        speed=1000000000,
        switchport=False,
        switchport_mode="NONE",
        vrf="default",
        spanning_tree_portfast=portfast,
    )


def test_compare_stp_edge() -> None:
    batfish_index = {
        "ge-0/0/0": _bf_iface_portfast("ge-0/0/0", False),
        "ge-0/0/0.0": _bf_iface_portfast("ge-0/0/0.0", False),
        "ge-0/0/1": _bf_iface_portfast("ge-0/0/1", True),
        "ge-0/0/2": _bf_iface_portfast("ge-0/0/2", None),
        "ge-0/0/3": _bf_iface_portfast("ge-0/0/3", True),
        "ge-0/0/5": _bf_iface_portfast("ge-0/0/5", False),
        "ge-0/0/5.0": _bf_iface_portfast("ge-0/0/5.0", True),
        "ge-0/0/50": _bf_iface_portfast("ge-0/0/50", True),
    }
    real_edge = {
        "ge-0/0/0": True,  # mismatch
        "ge-0/0/1": True,  # match
        "ge-0/0/2": False,  # None is not portfast: match
        "ge-0/0/3": False,  # mismatch
        "ge-0/0/4": True,  # not in Batfish: not compared here
        "ge-0/0/5": True,  # portfast on the unit: match
    }
    assert JunosValidator._compare_stp_edge(real_edge, batfish_index) == {
        "ge-0/0/0": {
            "spanning_tree_portfast": (
                "Batfish: ge-0/0/0=False, ge-0/0/0.0=False; JUNOS: edge=True"
            )
        },
        "ge-0/0/3": {
            "spanning_tree_portfast": "Batfish: ge-0/0/3=True; JUNOS: edge=False"
        },
    }


def _description_ifaces(
    junos_description: str | None, bf_description: str | None
) -> tuple[JunosInterface, InterfaceProperties]:
    real_iface = JunosInterface(
        name="ge-0/0/4",
        state=JunosInterfaceState(admin=True, line=True),
        speed=int(1e9),
        bandwidth=int(1e9),
        mtu=2014,
        interface_type="Physical interface",
        description=junos_description,
    )
    bf_iface = InterfaceProperties(
        name="ge-0/0/4",
        access_vlan=None,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=int(1e9),
        description=bf_description,
        native_vlan=None,
        mtu=2000,
        speed=int(1e9),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    return real_iface, bf_iface


def test_compare_interfaces_description_match() -> None:
    real_iface, bf_iface = _description_ifaces("from-range", "from-range")
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {}


def test_compare_interfaces_description_mismatch() -> None:
    # e.g. a description Junos applies from an interface-range whose member
    # Batfish does not expand.
    real_iface, bf_iface = _description_ifaces("from-range", None)
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {
        "description": "Batfish: None, JUNOS: 'from-range'"
    }


@pytest.mark.parametrize(
    "junos_description,bf_description,reported",
    [
        # The first byte of a character Junos rejected: not compared.
        ("\\xc3", None, False),
        ("\\xe2", None, False),
        # Batfish has a description, so the two are compared.
        ("\\xe2", "own", True),
        # More than the lone byte.
        ("\\xe2 uplink", None, True),
        # Not a byte that starts a UTF-8 character.
        ("\\x80", None, True),
    ],
)
def test_compare_interfaces_description_lone_byte(
    junos_description: str, bf_description: str | None, reported: bool
) -> None:
    real_iface, bf_iface = _description_ifaces(junos_description, bf_description)
    diff = JunosValidator._compare_interfaces(real_iface, bf_iface)
    assert ("description" in diff) == reported


def test_compare_interfaces_description_unit_ignored() -> None:
    # Batfish gives a unit its port's description; Junos reports none.
    real_iface, bf_iface = _description_ifaces(None, "own")
    real_iface = attr.evolve(
        real_iface, name="ge-0/0/4.0", interface_type="Logical interface"
    )
    bf_iface = attr.evolve(bf_iface, name="ge-0/0/4.0")
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {}


@pytest.mark.parametrize(
    "junos_traps,bf_traps,reported",
    [
        (True, None, False),  # the default: traps on, Batfish has no property
        (None, None, False),  # no interface flags in the output
        (False, None, True),  # `no-traps`, which Batfish cannot report
        (False, False, False),
        (True, False, True),
        (False, True, True),
    ],
)
def test_compare_interfaces_snmp_traps(
    junos_traps: bool | None, bf_traps: bool | None, reported: bool
) -> None:
    real_iface, bf_iface = _description_ifaces(None, None)
    real_iface = attr.evolve(real_iface, snmp_traps=junos_traps)
    bf_iface = attr.evolve(bf_iface, snmp_traps=bf_traps)
    expected = (
        {"snmp_traps": f"Batfish: {bf_traps}, JUNOS: {junos_traps}"} if reported else {}
    )
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == expected


def _isis_level(
    name: str, hello: float | None, hold: int | None, dis: bool | None
) -> JunosIsisInterfaceLevel:
    return JunosIsisInterfaceLevel(
        interface=name,
        level=2,
        passive=hello is None,
        hello_interval=hello,
        hold_time=hold,
        dis=dis,
    )


def _bf_isis_level(
    name: str, hello: int | None, hold: int | None
) -> IsisInterfaceLevelTimers:
    return IsisInterfaceLevelTimers(
        node="r1",
        interface=name,
        level=2,
        hello_interval=hello,
        hold_time=hold,
        mode="ACTIVE",
    )


def test_compare_isis_interface_timers() -> None:
    real = {
        ("ge-0/0/0.0", 2): _isis_level("ge-0/0/0.0", 9.0, 27, None),
        ("ge-0/0/1.0", 2): _isis_level("ge-0/0/1.0", 3.0, 9, True),
        ("ge-0/0/2.0", 2): _isis_level("ge-0/0/2.0", 9.0, 27, False),
        ("ge-0/0/3.0", 2): _isis_level("ge-0/0/3.0", 9.0, 27, None),
        ("lo0.0", 2): _isis_level("lo0.0", None, None, None),
    }
    batfish = [
        _bf_isis_level("ge-0/0/0.0", 9, 27),
        _bf_isis_level("ge-0/0/1.0", None, None),
        _bf_isis_level("ge-0/0/2.0", 9, 9),
        _bf_isis_level("lo0.0", None, None),
    ]
    assert JunosValidator._compare_isis_interface_timers(real, batfish) == {
        "ge-0/0/1.0 level 2": {
            "hello_interval": "Batfish: None; JUNOS: 3 (DIS)",
            "hold_time": "Batfish: None; JUNOS: 9 (DIS)",
        },
        "ge-0/0/2.0 level 2": {"hold_time": "Batfish: 9; JUNOS: 27 (non-DIS)"},
        "ge-0/0/3.0 level 2": {
            "isis": "Batfish: no IS-IS level 2; JUNOS: no DIS reported"
        },
    }


def test_validate_isis_interface_timers_without_device_data(tmp_path) -> None:
    assert JunosValidator(tmp_path).validate_isis_interface_timers([]) is None


def test_compare_evpn_ethernet_segment_routes() -> None:
    """A device type 1/4 route that Batfish does not have is a failure."""
    real = JunosEvpnEthernetSegmentRoute(
        route_type=4,
        route_distinguisher="10.255.0.1:0",
        esi="00112233445566778899",
        destination="4:10.255.0.1:0::112233445566778899:10.255.0.1",
        protocol="BGP",
    )
    failures = JunosValidator._compare_evpn_ethernet_segment_routes(
        [real], [_make_bf_evpn_route()]
    )
    assert list(failures) == [("10.255.0.1:0", real.destination)]
    assert "type 4" in failures[("10.255.0.1:0", real.destination)]
    assert JunosValidator._compare_evpn_ethernet_segment_routes([], []) == {}


def test_compare_unused_filters() -> None:
    from lab_validation.parsers.junos.commands.filters import JunosAppliedFilter
    from lab_validation.validators.batfish_models.unused_structures import (
        UnusedStructure,
    )

    applied = [
        JunosAppliedFilter(
            interface="lo0.0", family="inet6", direction="filter-input", name="F6"
        ),
        JunosAppliedFilter(
            interface="lo0.0", family="inet", direction="filter-input", name="F4"
        ),
    ]
    structures = [
        # Applied under inet6: Batfish is wrong to call it unused.
        UnusedStructure(struct_type="firewall family inet6 filter", struct_name="F6"),
        # Not applied: Batfish is right.
        UnusedStructure(struct_type="firewall family inet6 filter", struct_name="X"),
        # An inet filter named F6 is not the inet6 filter the device applies.
        UnusedStructure(struct_type="firewall filter", struct_name="F6"),
        UnusedStructure(struct_type="firewall filter", struct_name="F4"),
    ]
    assert JunosValidator._compare_unused_filters(applied, structures) == {
        "F6": [
            "Batfish: unused firewall family inet6 filter, "
            "Junos: applied to lo0.0 family inet6 (filter-input)"
        ],
        "F4": [
            "Batfish: unused firewall filter, "
            "Junos: applied to lo0.0 family inet (filter-input)"
        ],
    }


def test_compare_undefined_vlans() -> None:
    from lab_validation.validators.batfish_models.undefined_references import (
        UndefinedReference,
    )

    vlans = [
        JunosVlanName("MACVRF", "V900", frozenset()),
        JunosVlanName("default-switch", "default", frozenset()),
    ]
    references = [
        # A mac-vrf instance's VLAN: Batfish is wrong to call it undefined.
        UndefinedReference(
            struct_type="vlan", ref_name="V900", context="interface vlan"
        ),
        # A VLAN the device does not have: Batfish is right.
        UndefinedReference(
            struct_type="vlan", ref_name="V999", context="interface vlan"
        ),
        # Another structure type with a VLAN's name is not compared.
        UndefinedReference(
            struct_type="policy-statement", ref_name="V900", context="x"
        ),
    ]
    assert JunosValidator._compare_undefined_vlans(vlans, references) == {
        "V900": [
            "Batfish: undefined vlan (interface vlan), "
            "Junos: show vlans lists it in routing instance MACVRF"
        ]
    }


def test_compare_unused_vlans() -> None:
    from lab_validation.validators.batfish_models.unused_structures import (
        UnusedStructure,
    )

    vlans = [
        JunosVlanName("MACVRF", "V900", frozenset({"ge-0/0/1.0", "ge-0/0/0.0"})),
        JunosVlanName("MACVRF", "V901", frozenset()),
    ]
    structures = [
        # Has member ports: Batfish is wrong to call it unused.
        UnusedStructure(struct_type="mac-vrf vlan", struct_name="MACVRF V900"),
        # No member ports: Batfish is right.
        UnusedStructure(struct_type="mac-vrf vlan", struct_name="MACVRF V901"),
        # Another instance's VLAN of the same name.
        UnusedStructure(struct_type="mac-vrf vlan", struct_name="OTHER V900"),
    ]
    assert JunosValidator._compare_unused_vlans(vlans, structures) == {
        "MACVRF V900": [
            "Batfish: unused mac-vrf vlan, Junos: show vlans lists V900 in "
            "routing instance MACVRF with members ge-0/0/0.0, ge-0/0/1.0"
        ]
    }


def test_validate_undefined_references_no_device_data(tmp_path: Path) -> None:
    assert JunosValidator(tmp_path).validate_undefined_references([]) is None


def test_validate_unused_structures_no_device_data(tmp_path: Path) -> None:
    assert JunosValidator(tmp_path).validate_unused_structures([]) is None


def _mtu_ifaces(
    inet_mtu: int | None, bf_mtu: int
) -> tuple[JunosInterface, InterfaceProperties]:
    real_iface = JunosInterface(
        name="ge-0/0/0.0",
        state=JunosInterfaceState(admin=True, line=True),
        speed=int(1e9),
        bandwidth=int(1e9),
        mtu=inet_mtu,
        interface_type="Logical interface",
        inet_mtu=inet_mtu,
    )
    bf_iface = InterfaceProperties(
        name="ge-0/0/0.0",
        active=True,
        all_prefixes=["10.0.0.0/31"],
        allowed_vlans=None,
        bandwidth=int(1e9),
        description=None,
        mtu=bf_mtu,
        speed=int(1e9),
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    return real_iface, bf_iface


def test_compare_interfaces_inet_mtu_mismatch() -> None:
    real_iface, bf_iface = _mtu_ifaces(9178, 9192)
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {
        "mtu": "Batfish: 9192, JUNOS: inet MTU 9178"
    }


def test_compare_interfaces_inet_mtu_match() -> None:
    real_iface, bf_iface = _mtu_ifaces(1500, 1500)
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {}


def test_compare_interfaces_no_inet_mtu_not_compared() -> None:
    # A unit without family inet, or a physical port, has no inet MTU.
    real_iface, bf_iface = _mtu_ifaces(None, 9192)
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {}


def test_compare_interfaces_irb_inet_mtu_mismatch() -> None:
    # An irb unit's inet MTU is compared as any other unit's
    # (batfish/batfish#10798).
    real_iface, bf_iface = _mtu_ifaces(1514, 1500)
    real_iface = attr.evolve(real_iface, name="irb.200")
    bf_iface = attr.evolve(bf_iface, name="irb.200")
    assert JunosValidator._compare_interfaces(real_iface, bf_iface) == {
        "mtu": "Batfish: 1500, JUNOS: inet MTU 1514"
    }


def _main_rib_validator(tmp_path: Path, table: str, rts: list) -> JunosValidator:
    output = {
        "route-information": [
            {"route-table": [{"table-name": [{"data": table}], "rt": rts}]}
        ]
    }
    (tmp_path / JunosValidator.SHOW_ROUTE_FILENAME).write_text(json.dumps(output))
    return JunosValidator(tmp_path)


def _rt(network: str, protocol: str, preference: str, **entry: object) -> dict:
    return {
        "rt-destination": [{"data": network}],
        "rt-entry": [
            {
                "active-tag": [{"data": "*"}],
                "protocol-name": [{"data": protocol}],
                "preference": [{"data": preference}],
                **entry,
            }
        ],
    }


def _underlay_nh(number: int) -> dict:
    return {
        "to": [{"data": f"10.0.{number}.1"}],
        "via": [{"data": f"ge-0/0/{number}.0"}],
    }


def _vtep_route(vtep: str) -> MainRibRoute:
    return MainRibRoute(
        vrf="default",
        network="10.1.0.0/24",
        next_hop=NextHopVtep(vni=50000, vtep=vtep),
        protocol="ibgp",
        metric=0,
        admin=170,
        tag=None,
    )


@pytest.mark.parametrize(
    "vteps, failures",
    [
        # One overlay route resolves over both underlay next hops.
        (["192.0.2.1"], 0),
        (["192.0.2.1", "192.0.2.2"], 0),
        (["192.0.2.1", "192.0.2.2", "192.0.2.3"], 1),
        ([], 2),
    ],
)
def test_validate_main_rib_routes_vtep_underlay_ecmp(
    tmp_path: Path, vteps: list[str], failures: int
) -> None:
    validator = _main_rib_validator(
        tmp_path,
        "inet.0",
        [_rt("10.1.0.0/24", "EVPN", "170", nh=[_underlay_nh(1), _underlay_nh(2)])],
    )
    routes = [_vtep_route(vtep) for vtep in vteps]
    assert len(validator.validate_main_rib_routes(routes)) == failures


@pytest.mark.parametrize("device_has_reject", [True, False])
def test_validate_main_rib_routes_local_discard(
    tmp_path: Path, device_has_reject: bool
) -> None:
    """A link-down interface has a Local Reject route on some devices."""
    rts = []
    if device_has_reject:
        rts.append(
            _rt("10.1.0.1/32", "Local", "0", **{"nh-type": [{"data": "Reject"}]})
        )
    batfish = MainRibRoute(
        vrf="default",
        network="10.1.0.1/32",
        next_hop=NextHopDiscard(),
        protocol="local",
        metric=0,
        admin=0,
        tag=None,
    )
    validator = _main_rib_validator(tmp_path, "inet.0", rts)
    assert validator.validate_main_rib_routes([batfish]) == {}


@pytest.mark.parametrize(
    "name,device_mode,batfish_mode,expected",
    [
        ("ge-0/0/0.0", "TRUNK", "TRUNK", {}),
        ("ge-0/0/0.0", "NONE", None, {}),
        # A unit whose mode the device output does not give.
        ("ae0.100", None, "NONE", {}),
        # Management interfaces are not compared.
        ("fxp0.0", "NONE", "ACCESS", {}),
        (
            "ge-0/0/0.0",
            "TRUNK",
            "ACCESS",
            {"switchport_mode": "Batfish: ACCESS, JUNOS: TRUNK"},
        ),
        (
            "ge-0/0/0.0",
            "ACCESS",
            None,
            {"switchport_mode": "Batfish: NONE, JUNOS: ACCESS"},
        ),
    ],
)
def test_compare_interfaces_switchport_mode(
    name: str,
    device_mode: str | None,
    batfish_mode: str | None,
    expected: dict[str, str],
) -> None:
    real = JunosInterface(
        name=name,
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=1000,
        mtu=None,
        interface_type="Logical interface",
        switchport_mode=device_mode,
    )
    batfish = InterfaceProperties(
        name=name,
        active=True,
        all_prefixes=[],
        allowed_vlans="",
        bandwidth=1000,
        description=None,
        mtu=1500,
        speed=1000,
        switchport=batfish_mode not in (None, "NONE"),
        switchport_mode=batfish_mode,
        vrf="default",
    )
    assert JunosValidator._compare_interfaces(real, batfish) == expected


def _switchport(
    name: str,
    mode: str,
    allowed_vlans: str = "",
    access_vlan: int | None = None,
) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        access_vlan=access_vlan,
        active=True,
        all_prefixes=[],
        allowed_vlans=allowed_vlans,
        bandwidth=1000,
        description=None,
        mtu=1500,
        speed=1000,
        switchport=mode != "NONE",
        switchport_mode=mode,
        vrf="default",
    )


def _unit(name: str, mode: str) -> JunosInterface:
    return JunosInterface(
        name=name,
        state=JunosInterfaceState(admin=True, line=True),
        speed=None,
        bandwidth=1000,
        mtu=None,
        interface_type="Logical interface",
        switchport_mode=mode,
    )


_VLANS = [
    JunosVlan("default-switch", 10, frozenset({"ge-0/0/0.0", "ge-0/0/1.0"})),
    JunosVlan("default-switch", 20, frozenset()),
    JunosVlan("MV", 40, frozenset({"ge-0/0/4.0"})),
]


@pytest.mark.parametrize(
    "real,batfish,expected",
    [
        # Batfish has the trunk with no VLAN.
        (
            _unit("ge-0/0/0.0", "TRUNK"),
            _switchport("ge-0/0/0.0", "TRUNK"),
            {"vlans": "Batfish: [], JUNOS: [10]"},
        ),
        # VLAN 30 does not exist, and VLAN 40 is another instance's.
        (
            _unit("ge-0/0/0.0", "TRUNK"),
            _switchport("ge-0/0/0.0", "TRUNK", "10,30-40"),
            {},
        ),
        # The port is in no list of VLAN 20.
        (
            _unit("ge-0/0/0.0", "TRUNK"),
            _switchport("ge-0/0/0.0", "TRUNK", "10,20"),
            {"vlans": "Batfish: [10, 20], JUNOS: [10]"},
        ),
        (
            _unit("ge-0/0/1.0", "ACCESS"),
            _switchport("ge-0/0/1.0", "ACCESS", access_vlan=10),
            {},
        ),
        (
            _unit("ge-0/0/1.0", "ACCESS"),
            _switchport("ge-0/0/1.0", "ACCESS", access_vlan=20),
            {"vlans": "Batfish: [20], JUNOS: [10]"},
        ),
        # A port in no VLAN, which Batfish puts in one.
        (
            _unit("ge-0/0/2.0", "ACCESS"),
            _switchport("ge-0/0/2.0", "ACCESS", access_vlan=40),
            {"vlans": "Batfish: [40], JUNOS: []"},
        ),
        (
            _unit("ge-0/0/4.0", "ACCESS"),
            _switchport("ge-0/0/4.0", "NONE"),
            {
                "switchport_mode": "Batfish: NONE, JUNOS: ACCESS",
                "vlans": "Batfish: [], JUNOS: [40]",
            },
        ),
        # Not a switch port on the device.
        (_unit("ge-0/0/3.0", "NONE"), _switchport("ge-0/0/3.0", "NONE"), {}),
    ],
)
def test_compare_interfaces_vlans(
    real: JunosInterface,
    batfish: InterfaceProperties,
    expected: dict[str, str],
) -> None:
    assert JunosValidator._compare_interfaces(real, batfish, vlans=_VLANS) == expected


@pytest.mark.parametrize(
    "filename,content",
    [
        (
            "show_vlans_|_display_json.txt",
            {"l2ng-l2ald-vlan-instance-information": [{}]},
        ),
        (
            "show_bridge_domain_|_display_json.txt",
            {"l2ald-bridge-instance-information": [{}]},
        ),
    ],
)
def test_parse_vlans(tmp_path: Path, filename: str, content: dict) -> None:
    assert JunosValidator(tmp_path)._parse_vlans() is None
    (tmp_path / filename).write_text(json.dumps(content))
    assert JunosValidator(tmp_path)._parse_vlans() == []


def _write_tunnel_unit_show(device_path: Path) -> None:
    """A `show interfaces` output with lt-0/0/10.0, lt-0/0/10.32767, and irb.10."""

    def interface(name: str, units: list[str]) -> dict:
        return {
            "name": [{"data": name}],
            "admin-status": [{"data": "up"}],
            "oper-status": [{"data": "up"}],
            "logical-interface": [
                {
                    "name": [{"data": f"{name}.{unit}"}],
                    "if-config-flags": [{"iff-up": [{"data": [None]}]}],
                }
                for unit in units
            ],
        }

    show = {
        "interface-information": [
            {
                "physical-interface": [
                    interface("lt-0/0/10", ["0", "32767"]),
                    interface("irb", ["10"]),
                ]
            }
        ]
    }
    device_path.mkdir(parents=True)
    (device_path / JunosValidator.SHOW_INTERFACE_FILENAME).write_text(json.dumps(show))


@pytest.mark.parametrize("config_dir", ["configs", "show"])
def test_validate_interface_properties_configured_tunnel_unit(
    tmp_path: Path, config_dir: str
) -> None:
    device_path = tmp_path / "show" / "dut"
    _write_tunnel_unit_show(device_path)
    config_path = tmp_path / config_dir / "dut"
    config_path.mkdir(parents=True, exist_ok=True)
    (config_path / "show_configuration_|_display_set.txt").write_text(
        "set interfaces lt-0/0/10 unit 0 encapsulation ethernet\n"
        "set interfaces irb unit 10 family inet address 10.0.0.1/24\n"
    )

    diffs = JunosValidator(device_path).validate_interface_properties([], set())

    # Not the units Junos adds, nor the interfaces without a unit.
    assert sorted(diffs) == ["irb.10", "lt-0/0/10.0"]
    assert diffs["irb.10"].startswith("Missing interface in Batfish")


@pytest.mark.parametrize(
    "config,configured",
    [
        ("set interfaces st0 unit 0", {"st0.0"}),
        ("set interfaces ip-0/0/10 unit 1 tunnel source 10.0.0.1", {"ip-0/0/10.1"}),
        ("set interfaces gr-0/0/10 unit 2 family inet", {"gr-0/0/10.2"}),
        ("set logical-systems ls1 interfaces irb unit 3 family inet", {"irb.3"}),
        # Other prefixes stay excluded whether or not they are configured.
        ("set interfaces fxp0 unit 0 family inet\nset interfaces em0 unit 0", set()),
        # Only the interfaces hierarchy sets a unit.
        ("set protocols ospf area 0.0.0.0 interface irb.10", set()),
        ("set interfaces irb unit 10\ndeactivate interfaces irb unit 10", set()),
        ("set interfaces irb unit 10\ndeactivate interfaces irb", set()),
        ("set interfaces irb unit 10\ndeactivate interfaces", set()),
        (
            "set logical-systems ls1 interfaces irb unit 3\n"
            "deactivate logical-systems ls1",
            set(),
        ),
        (
            "set logical-systems ls1 interfaces irb unit 3\ndeactivate interfaces irb",
            set(),
        ),
        # Deactivating something else leaves the unit.
        (
            "set interfaces irb unit 1 family inet address 10.0.0.1/24\n"
            "set interfaces irb unit 10\n"
            "deactivate interfaces irb unit 1 family inet address 10.0.0.1/24\n"
            "deactivate interfaces irb unit 10",
            {"irb.1"},
        ),
    ],
)
def test_parse_configured_tunnel_units(
    tmp_path: Path, config: str, configured: set[str]
) -> None:
    device_path = tmp_path / "show" / "dut"
    device_path.mkdir(parents=True)
    (device_path / "show_configuration_|_display_set.txt").write_text(config)

    assert JunosValidator(device_path)._parse_configured_tunnel_units() == configured


def test_parse_configured_tunnel_units_invalid_utf8(tmp_path: Path) -> None:
    # junos_description_non_ascii: Junos keeps only the first byte of a
    # character it rejects.
    device_path = tmp_path / "show" / "dut"
    device_path.mkdir(parents=True)
    (device_path / "show_configuration_|_display_set.txt").write_bytes(
        b"set interfaces irb description \xc3\nset interfaces irb unit 10\n"
    )

    assert JunosValidator(device_path)._parse_configured_tunnel_units() == {"irb.10"}


def _type3(rd: str, tag: int, originator: str) -> JunosEvpnInclusiveMulticastRoute:
    return JunosEvpnInclusiveMulticastRoute(
        route_distinguisher=rd,
        ethernet_tag=tag,
        originator_ip=originator,
        destination=f"3:{rd}::{tag}::{originator}",
        protocol="BGP",
    )


def test_compare_evpn_inclusive_multicast_routes() -> None:
    """A device type 3 route matches a Batfish route with its RD and, as the
    network, its originator's /32; one that Batfish lacks is a failure."""
    real = [
        _type3("10.255.0.1:100", 100, "10.255.0.1"),
        _type3("10.255.0.2:100", 100, "10.255.0.2"),
    ]
    bf_match = _make_bf_evpn_route(
        network="10.255.0.2/32", route_distinguisher="10.255.0.2:100"
    )
    bf_other = _make_bf_evpn_route()
    failures, matched = JunosValidator._compare_evpn_inclusive_multicast_routes(
        real, [bf_match, bf_other]
    )
    assert list(failures) == [("type3", "10.255.0.1:100", "10.255.0.1/32")]
    assert "type 3 route 3:10.255.0.1:100::100::10.255.0.1" in next(
        iter(failures.values())
    )
    assert matched == [bf_match]
    assert JunosValidator._compare_evpn_inclusive_multicast_routes([], []) == (
        {},
        [],
    )


def test_compare_evpn_inclusive_multicast_routes_per_vni() -> None:
    """Type 3 routes that differ only in their Ethernet tag match one
    Batfish route, which has no Ethernet tag."""
    real = [
        _type3("172.16.0.1:1", 10100, "172.16.0.1"),
        _type3("172.16.0.1:1", 10200, "172.16.0.1"),
    ]
    bf = [
        _make_bf_evpn_route(network="172.16.0.1/32", route_distinguisher="172.16.0.1:1")
    ]
    assert JunosValidator._compare_evpn_inclusive_multicast_routes(real, bf) == (
        {},
        bf,
    )


def test_validate_evpn_rib_routes_type3(tmp_path: Path) -> None:
    """A Batfish type 3 route that matches the device is not reported as an
    extra route by the type 5 comparison, and a missing one is reported."""
    routes = [
        {
            "rt-destination": [{"data": dest}],
            "rt-entry": [
                {
                    "active-tag": [{"data": "*"}],
                    "protocol-name": [{"data": protocol}],
                    "preference": [{"data": "170"}],
                }
            ],
        }
        for dest, protocol in [
            ("3:10.255.0.1:100::100::10.255.0.1", "EVPN"),
            ("3:10.255.0.2:100::100::10.255.0.2", "BGP"),
        ]
    ]
    output = {
        "route-information": [
            {"route-table": [{"table-name": [{"data": "bgp.evpn.0"}], "rt": routes}]}
        ]
    }
    (tmp_path / JunosValidator.SHOW_ROUTE_FILENAME).write_text(json.dumps(output))
    validator = JunosValidator(tmp_path)
    bf = [
        _make_bf_evpn_route(
            network="10.255.0.1/32", route_distinguisher="10.255.0.1:100"
        )
    ]
    assert list(validator.validate_evpn_rib_routes(bf)) == [
        ("type3", "10.255.0.2:100", "10.255.0.2/32")
    ]
    assert len(validator.validate_evpn_rib_routes([])) == 2


def _write_type5(
    tmp_path: Path, communities: list[str] | None, protocol: str = "BGP"
) -> JunosValidator:
    """A device with one type 5 route and, unless communities is None, that
    route's communities in the BGP detail output."""

    def output(entry: dict[str, Any]) -> str:
        route = {
            "rt-destination": [{"data": "5:10.255.0.1:2::0::10.2.1.0::24"}],
            "rt-entry": [entry],
        }
        table = {"table-name": [{"data": "bgp.evpn.0"}], "rt": [route]}
        return json.dumps({"route-information": [{"route-table": [table]}]})

    (tmp_path / JunosValidator.SHOW_ROUTE_FILENAME).write_text(
        output(
            {
                "active-tag": [{"data": "*"}],
                "protocol-name": [{"data": protocol}],
                "preference": [{"data": "170"}],
                "as-path": [{"data": "65000 I"}],
            }
        )
    )
    if communities is not None:
        (tmp_path / JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME).write_text(
            output(
                {
                    "active-tag": [{"data": "*"}],
                    "communities": [
                        {"extended-community": [{"data": c} for c in communities]}
                    ],
                }
            )
        )
    return JunosValidator(tmp_path)


def _bf_type5(communities: list[str]) -> EvpnRibRoute:
    return attr.evolve(
        _make_bf_evpn_route(network="10.2.1.0/24", route_distinguisher="10.255.0.1:2"),
        as_path=(65000,),
        communities=communities,
    )


def test_validate_evpn_rib_routes_type5_communities_differ(tmp_path: Path) -> None:
    validator = _write_type5(
        tmp_path, ["65000:100", "target:65000:22", "encapsulation:vxlan(0x8)"]
    )
    assert validator.validate_evpn_rib_routes([_bf_type5(["2:65000:2"])]) == {
        ("10.255.0.1:2", "10.2.1.0/24"): {
            "communities": ("Batfish: ['2:65000:2'], real: ['2:65000:22', '65000:100']")
        }
    }


def test_validate_evpn_rib_routes_type5_communities_equal(tmp_path: Path) -> None:
    validator = _write_type5(
        tmp_path,
        [
            "target:65000:22",
            "encapsulation:vxlan(0x8)",
            "router-mac:00:00:5e:00:53:01",
            "no-export",
            "target:10.0.0.1:5",
            "target:100000:1",
            "65000:100",
        ],
    )
    bf = _bf_type5(
        [
            "65000:100",
            "514:100000:1",
            "258:167772161L:5",
            "65535:65281",
            "2:65000:22",
        ]
    )
    assert validator.validate_evpn_rib_routes([bf]) == {}


@pytest.mark.parametrize(
    "communities,protocol",
    [
        # No detail file.
        (None, "BGP"),
        # A route the device originates is not compared.
        (["target:65000:22"], "EVPN"),
    ],
)
def test_validate_evpn_rib_routes_type5_communities_unknown(
    tmp_path: Path, communities: list[str] | None, protocol: str
) -> None:
    validator = _write_type5(tmp_path, communities, protocol)
    assert validator.validate_evpn_rib_routes([_bf_type5(["2:65000:2"])]) == {}


def test_validate_evpn_rib_routes_type5_not_in_detail(tmp_path: Path) -> None:
    validator = _write_type5(tmp_path, ["target:65000:22"])
    (tmp_path / JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME).write_text(
        json.dumps({"route-information": [{"route-table": []}]})
    )
    assert validator.validate_evpn_rib_routes([_bf_type5(["2:65000:2"])]) == {}


@pytest.mark.parametrize(
    "community",
    [
        "origin:65000:1",
        "large:65000:1:1",
        "mac-mobility:0x1 (sequence 1)",
        "unknown",
    ],
)
def test_validate_evpn_rib_routes_type5_unsupported_community(
    tmp_path: Path, community: str
) -> None:
    validator = _write_type5(tmp_path, [community])
    with pytest.raises(ValueError, match="community"):
        validator.validate_evpn_rib_routes([_bf_type5([])])


def test_add_evpn_originated_as_paths(tmp_path: Path) -> None:
    """An originated route's AS path comes from the extensive output when
    the lab collected it, and is then compared with Batfish's.
    """
    (tmp_path / JunosValidator.SHOW_EVPN_ROUTE_EXTENSIVE_FILENAME).write_text(
        json.dumps(
            {
                "route-information": [
                    {
                        "route-table": [
                            {
                                "table-name": [{"data": "bgp.evpn.0"}],
                                "rt": [
                                    {
                                        "rt-destination": [
                                            {
                                                "data": "5:172.16.0.100:10000::0::192.168.99.0::24"
                                            }
                                        ],
                                        "rt-entry": [
                                            {
                                                "active-tag": [{"data": "*"}],
                                                "protocol-name": [{"data": "EVPN"}],
                                                "as-path": [
                                                    {"data": "AS path: 65200 I"}
                                                ],
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ]
            }
        )
    )
    originated = _make_real_evpn_route(
        protocol="EVPN",
        next_hop_ip=None,
        next_hop_int=None,
        local_preference=None,
        as_path=None,
        origin_type=None,
    )
    received = _make_real_evpn_route(route_distinguisher="172.16.0.1:1")
    routes = JunosValidator(tmp_path)._add_evpn_originated_as_paths(
        [originated, received]
    )
    assert routes == [
        attr.evolve(originated, as_path=(65200,), origin_type="I"),
        received,
    ]
    bf = [_make_bf_evpn_route(as_path="65100 65200", origin_type="igp")]
    failures = JunosValidator._compare_evpn_routes(routes[:1], bf)
    assert "as_path" in failures[("172.16.0.100:10000", "192.168.99.0/24")]


def test_add_evpn_originated_as_paths_not_collected(tmp_path: Path) -> None:
    """Without the extensive output an originated route keeps no AS path."""
    originated = _make_real_evpn_route(protocol="EVPN", as_path=None, origin_type=None)
    assert JunosValidator(tmp_path)._add_evpn_originated_as_paths([originated]) == [
        originated
    ]
