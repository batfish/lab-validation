import math
from pathlib import Path

import attr
import pytest
from pybatfish.datamodel import NextHopDiscard, NextHopInterface
from pybatfish.datamodel.route import NextHopIp, NextHopVtep
from pyparsing import ParseException

from lab_validation.parsers.nxos.models.interfaces import NxosInterface
from lab_validation.parsers.nxos.models.routes import (
    NxosBgpRoute,
    NxosEvpnRoute,
    NxosMainRibRoute,
)
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.NxosValidator import NxosValidator


def test_tag_compatible() -> None:
    assert NxosValidator._tag_compatible(5, 5)
    assert NxosValidator._tag_compatible(None, 0)
    assert NxosValidator._tag_compatible(0, None)
    assert not NxosValidator._tag_compatible(1, None)
    assert not NxosValidator._tag_compatible(None, 1)
    assert not NxosValidator._tag_compatible(0, 1)


def test_compute_protocol_cost() -> None:
    # Anything equal is equal, even if nonsense
    assert NxosValidator.compute_protocol_cost("bar", "bar") == []
    # Direct vs connected
    assert NxosValidator.compute_protocol_cost("direct", "connected") == []
    # BGP is actually distinguished
    assert NxosValidator.compute_protocol_cost("bgp", "bgp") == []
    assert NxosValidator.compute_protocol_cost("bgp", "ibgp") == [("bgp subtype", 1.0)]
    assert NxosValidator.compute_protocol_cost("ibgp", "ibgp") == []
    assert NxosValidator.compute_protocol_cost("ibgp", "bgp") == [("bgp subtype", 1.0)]
    # BGP aggregates are special
    assert NxosValidator.compute_protocol_cost("bgp", "aggregate") == []
    # OSPF is actually distinguished
    assert NxosValidator.compute_protocol_cost("ospfE1", "ospf") == [
        ("ospf subtype", 1.0)
    ]
    # Incompatible protocols are infinite
    assert NxosValidator.compute_protocol_cost("bgp", "ospf") == [
        ("protocol", math.inf)
    ]


def test_compute_bgp_protocol_cost() -> None:
    assert NxosValidator.compute_bgp_protocol_cost("bgp", "bgp") == []
    assert NxosValidator.compute_bgp_protocol_cost("bgp", "ibgp") == [
        ("bgp subtype", 1.0)
    ]
    assert NxosValidator.compute_bgp_protocol_cost("ibgp", "ibgp") == []
    assert NxosValidator.compute_bgp_protocol_cost("ibgp", "bgp") == [
        ("bgp subtype", 1.0)
    ]
    assert NxosValidator.compute_bgp_protocol_cost("bgp_aggregate", "aggregate") == []


def test_compute_next_hop_cost() -> None:
    nxos_route = NxosMainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        protocol="direct",
        next_vrf=None,
        next_hop_ip="192.168.122.3",
        next_hop_int="Ethernet1",
        admin=0,
        metric=0,
        tag=0,
        evpn=False,
        segid=None,
        tunnelid=None,
    )
    assert (
        NxosValidator.compute_next_hop_cost(
            nxos_route, NextHopInterface(interface="Ethernet1")
        )
        == []
    )
    # NHINT mismatch
    assert NxosValidator.compute_next_hop_cost(
        attr.evolve(nxos_route, next_hop_int="Ethernet2"),
        NextHopInterface(interface="Ethernet1"),
    ) == [("nhint", 5.0)]
    # NHINT missing from Batfish (static nhint route should have it)
    assert NxosValidator.compute_next_hop_cost(
        attr.evolve(nxos_route, next_hop_int="Ethernet2", protocol="static"),
        NextHopIp(ip="192.168.122.3"),
    ) == [("asymmetric nhint", 5.0)]
    # NHINT missing from Batfish correctly (static nhip route)
    assert (
        NxosValidator.compute_next_hop_cost(
            attr.evolve(nxos_route, next_hop_int=None, protocol="static"),
            NextHopIp(ip="192.168.122.3"),
        )
        == []
    )
    # NHIP present and mismatch
    assert NxosValidator.compute_next_hop_cost(
        nxos_route, NextHopIp(ip="192.168.122.4")
    ) == [("nhip", 1.0)]


def test_compute_next_hop_cost_null_routed() -> None:
    nxos_route = NxosMainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        protocol="static",
        next_vrf=None,
        next_hop_ip=None,
        next_hop_int="Null0",
        admin=0,
        metric=0,
        tag=0,
        evpn=False,
        segid=None,
        tunnelid=None,
    )

    # Matching null route
    assert NxosValidator.compute_next_hop_cost(nxos_route, NextHopDiscard()) == []

    # Asymmetric null route, both directions
    assert NxosValidator.compute_next_hop_cost(
        nxos_route, NextHopIp(ip="192.168.122.3")
    ) == [("asymmetric null route", 10.0)]
    assert NxosValidator.compute_next_hop_cost(
        attr.evolve(nxos_route, next_hop_int="Ethernet1"), NextHopDiscard()
    ) == [("asymmetric null route", 10.0)]


def test_compute_next_hop_cost_vtep() -> None:
    nxos_route = NxosMainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        protocol="bgp",
        next_vrf="default",
        next_hop_ip="2.2.2.2",
        next_hop_int=None,
        admin=0,
        metric=0,
        tag=0,
        evpn=True,
        segid=100777,
        tunnelid="2.2.2.2",
    )

    # Matching vtep route
    assert (
        NxosValidator.compute_next_hop_cost(
            nxos_route, NextHopVtep(vni=100777, vtep="2.2.2.2")
        )
        == []
    )

    # Mismatches inside vtep
    assert NxosValidator.compute_next_hop_cost(
        nxos_route, NextHopVtep(vni=100776, vtep="2.2.2.2")
    ) == [("vni", 1.0)]
    assert NxosValidator.compute_next_hop_cost(
        nxos_route, NextHopVtep(vni=100777, vtep="1.1.1.1")
    ) == [("vtep", 1.0)]

    # Vtep and non-vtep
    assert NxosValidator.compute_next_hop_cost(nxos_route, NextHopDiscard()) == [
        ("asymmetric vtep", 10.0)
    ]
    # Vtep and non-vtep
    assert NxosValidator.compute_next_hop_cost(
        attr.evolve(nxos_route, evpn=False, segid=None, tunnelid=None),
        NextHopVtep(vni=100777, vtep="1.1.1.1"),
    ) == [("asymmetric vtep", 10.0)]


def test_compute_next_hop_cost_static() -> None:
    """
    NXOS static routes that resolve to a tunnel have segid and tunnelid set, but the EVPN field is not set.

    Check that such routes are compared correctly.
    """
    nxos_route = NxosMainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        protocol="static",
        next_vrf=None,
        next_hop_ip="2.2.2.2",
        next_hop_int=None,
        admin=1,
        metric=0,
        tag=0,
        evpn=False,
        segid=100777,
        tunnelid="12.12.12.12",
    )

    # BF has matching static route
    assert (
        NxosValidator.compute_next_hop_cost(nxos_route, NextHopIp(ip="2.2.2.2")) == []
    )

    # BF has EVPN route
    assert NxosValidator.compute_next_hop_cost(
        nxos_route, NextHopVtep(vni=100777, vtep="2.2.2.2")
    ) == [("asymmetric vtep", 10.0)]


def test_diff_routes_cost() -> None:
    nxos_route = NxosMainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        protocol="direct",
        next_vrf=None,
        next_hop_ip="192.168.122.3",
        next_hop_int="Ethernet1",
        admin=0,
        metric=0,
        tag=0,
        evpn=False,
        segid=None,
        tunnelid=None,
    )
    batfish_route = MainRibRoute(
        vrf="default",
        network="192.168.122.0/24",
        next_hop=NextHopInterface(interface="Ethernet1"),
        protocol="connected",
        metric=0,
        admin=0,
        tag=0,
    )
    assert NxosValidator._diff_routes_cost(batfish_route, nxos_route) == []
    # admin mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, admin=5)
    ) == [("admin", 2.0)]
    # metric mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, metric=5)
    ) == [("metric", 1.0)]
    # tag mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, tag=5)
    ) == [("tag", 1.0)]
    # next-hop mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, next_hop_int="Ethernet2")
    ) == [("nhint", 5.0)]
    # protocol mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, protocol="bgp")
    ) == [("protocol", math.inf)]
    # network mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, network="0.0.0.0/0")
    ) == [("network", math.inf)]
    # vrf mismatch
    assert NxosValidator._diff_routes_cost(
        batfish_route, attr.evolve(nxos_route, vrf="vrf")
    ) == [("vrf", math.inf)]


def test_validate_main_rib_routes_skips_management_vrf() -> None:
    # A management-VRF route present on only one side must not produce a failure: vrnetlab injects
    # management routes that are absent from the startup config Batfish parses.
    nxos_mgmt_route = NxosMainRibRoute(
        vrf="management",
        network="0.0.0.0/0",
        protocol="static",
        next_vrf=None,
        next_hop_ip="10.0.0.2",
        next_hop_int=None,
        admin=1,
        metric=0,
        tag=None,
        evpn=False,
        segid=None,
        tunnelid=None,
    )
    batfish_mgmt_route = MainRibRoute(
        vrf="management",
        network="10.0.0.0/24",
        next_hop=NextHopInterface(interface="mgmt0"),
        protocol="connected",
        metric=0,
        admin=0,
        tag=0,
    )
    # Management routes on either side are dropped, so there are no failures.
    assert (
        NxosValidator._validate_main_rib_routes([batfish_mgmt_route], [nxos_mgmt_route])
        == {}
    )

    # A non-management route still gets validated (and a missing match reported).
    default_route = MainRibRoute(
        vrf="default",
        network="1.1.1.1/32",
        next_hop=NextHopIp(ip="10.0.0.1"),
        protocol="isisL2",
        metric=41,
        admin=115,
        tag=None,
    )
    assert (
        NxosValidator._validate_main_rib_routes([default_route], [nxos_mgmt_route])
        != {}
    )


def test_bgp_equal() -> None:
    bf = BgpRibRoute(
        weight=0,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopInterface(interface="Ethernet1"),
        protocol="ibgp",
        as_path="1 2",
        metric=5,
        local_preference=100,
        communities=("1", "2", "3"),
        origin_protocol=None,
        origin_type="egp",
        tag=None,
    )
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=5,
        local_preference=100,
        weight=0,
        as_path=(1, 2),
        origin_type="e",
        protocol="ibgp",
    )
    assert NxosValidator._diff_bgp_routes_cost(bf, nxos) == []


def test_bgp_non_best_path() -> None:
    # Non-best-path show route should be ignored
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="2.2.2.2",
        best_path=False,
        metric=5,
        local_preference=100,
        weight=0,
        as_path=(1, 2),
        origin_type="e",
        protocol="bgp",
    )
    assert NxosValidator._validate_bgp_rib_routes([nxos], []) == {}


def test_bgp_compare_local_routes() -> None:
    # This batfish route should be interpreted as a local route
    bf = BgpRibRoute(
        weight=32768,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopDiscard(),
        protocol="bgp",
        as_path="",
        metric=0,
        local_preference=100,
        communities=(),
        origin_protocol="STATIC",
        origin_type="incomplete",
        tag=None,
    )
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
        protocol="bgp",
    )
    assert NxosValidator._diff_bgp_routes_cost(bf, nxos) == []


def test_diff_bgp_next_hop_cost_discard() -> None:
    nh = NextHopDiscard()
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
        protocol="bgp",
    )
    assert NxosValidator._diff_bgp_next_hop_cost(nh, nxos) == []

    mismatch_ip = attr.evolve(nxos, next_hop_ip="1.1.1.1")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_ip) == [("nhip", 2.0)]


def test_diff_bgp_next_hop_cost_ip() -> None:
    nh = NextHopIp("1.1.1.1")
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="1.1.1.1",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
        protocol="bgp",
    )
    assert NxosValidator._diff_bgp_next_hop_cost(nh, nxos) == []

    mismatch_ip = attr.evolve(nxos, next_hop_ip="2.2.2.2")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_ip) == [("nhip", 1.0)]

    mismatch_discard = attr.evolve(nxos, next_hop_ip="0.0.0.0")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_discard) == [
        ("nhip", 2.0)
    ]


def test_diff_bgp_next_hop_cost_interface() -> None:
    nh = NextHopInterface("Ethernet0")
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
        protocol="bgp",
    )
    assert NxosValidator._diff_bgp_next_hop_cost(nh, nxos) == []

    mismatch_ip = attr.evolve(nxos, next_hop_ip="1.1.1.1")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_ip) == [("nhip", 2.0)]


def test_diff_bgp_next_hop_cost_vtep() -> None:
    nh = NextHopVtep(1, "1.1.1.1")
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="1.1.1.1",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
        protocol="bgp",
    )
    assert NxosValidator._diff_bgp_next_hop_cost(nh, nxos) == []

    mismatch_ip = attr.evolve(nxos, next_hop_ip="2.2.2.2")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_ip) == [("nhip", 1.0)]

    mismatch_discard = attr.evolve(nxos, next_hop_ip="0.0.0.0")
    assert NxosValidator._diff_bgp_next_hop_cost(nh, mismatch_discard) == [
        ("nhip", 2.0)
    ]


def test_bgp_not_equal() -> None:
    """Test when the routes don't match."""
    bf = BgpRibRoute(
        weight=0,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopInterface(interface="Ethernet1"),
        protocol="ibgp",
        as_path="1 2",
        metric=5,
        local_preference=100,
        communities=("1", "2", "3"),
        origin_protocol=None,
        origin_type="egp",
        tag=None,
    )
    nxos = NxosBgpRoute(
        vrf="default",
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=6,
        local_preference=101,
        weight=1,
        as_path=(1, 2, 3),
        origin_type="i",
        protocol="bgp",
    )
    assert set(NxosValidator._diff_bgp_routes_cost(bf, nxos)) == {
        ("bgp subtype", 1.0),
        ("as_path", 1.0),
        ("local_preference", 1.0),
        ("origin_type", 1.0),
        ("metric", 1.0),
        ("weight", 1.0),
    }


def test_origin_types() -> None:
    assert NxosValidator._bgp_origin_type_compatible("igp", "i")
    assert not NxosValidator._bgp_origin_type_compatible("igp", "e")
    assert not NxosValidator._bgp_origin_type_compatible("igp", "?")
    assert NxosValidator._bgp_origin_type_compatible("egp", "e")
    assert not NxosValidator._bgp_origin_type_compatible("egp", "i")
    assert not NxosValidator._bgp_origin_type_compatible("egp", "?")
    assert NxosValidator._bgp_origin_type_compatible("incomplete", "?")
    assert not NxosValidator._bgp_origin_type_compatible("incomplete", "e")
    assert not NxosValidator._bgp_origin_type_compatible("incomplete", "i")


def test_interface_equal() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode=None,
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )

    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {}


def test_interface_equal_switchport_mode() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode="access",
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode="ACcess",
        vrf="default",
    )

    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {}


def test_interface_not_equal_active() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode=None,
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=False,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )

    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {
        "active": "Batfish: False, NXOS: admin=True line=True"
    }


def test_interface_vlan_vni_backed_skips_active() -> None:
    """VLAN interface with VNI backing: skip active mismatch (pre-dataplane)."""
    nxos_interface = NxosInterface(
        name="Vlan777",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode=None,
    )
    bf_interface = InterfaceProperties(
        name="Vlan777",
        access_vlan=None,
        active=False,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="TENANT-777",
    )
    assert "active" not in NxosValidator._compare_interfaces(
        nxos_interface, bf_interface, {"Vlan777"}
    )


def test_interface_vlan_no_vni_reports_active() -> None:
    """VLAN interface without VNI backing: report active mismatch."""
    nxos_interface = NxosInterface(
        name="Vlan777",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode=None,
    )
    bf_interface = InterfaceProperties(
        name="Vlan777",
        access_vlan=None,
        active=False,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="TENANT-777",
    )
    assert "active" in NxosValidator._compare_interfaces(
        nxos_interface, bf_interface, set()
    )


def test_interface_not_equal_bandwidth() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=1,
        mode=None,
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {
        "bandwidth": "Batfish: 10000000, NXOS: 1"
    }


def test_interface_not_equal_mtu() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=15,
        bandwidth=10000000,
        mode=None,
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {
        "mtu": "Batfish: 1500, NXOS: 15"
    }


def test_interface_not_equal_switchport() -> None:
    nxos_interface = NxosInterface(
        name="Ethernet1/2",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=10000000,
        mode="access",
    )

    bf_interface = InterfaceProperties(
        name="Ethernet1/2",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )

    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {
        "switchport_mode": "Batfish: None, NXOS: access"
    }


def test_mgmt_route_skipped() -> None:
    batfish_routes = []
    real_routes = [
        NxosMainRibRoute(
            vrf="default",
            network="192.168.122.0/24",
            protocol="direct",
            next_vrf=None,
            next_hop_ip=None,
            next_hop_int="mgmt0",
            admin=0,
            metric=0,
            tag=0,
            evpn=False,
            segid=None,
            tunnelid=None,
        )
    ]
    assert NxosValidator._validate_main_rib_routes(batfish_routes, real_routes) == {}


_NXOS_EVPN = NxosEvpnRoute(
    route_distinguisher="1.1.1.1:3",
    network="192.168.10.0/24",
    next_hop_ip="1.1.1.1",
    metric=0,
    local_preference=100,
    weight=32768,
    as_path=(),
    best_path=True,
    origin_type="?",
)

_BF_EVPN = EvpnRibRoute(
    vrf="default",
    network="192.168.10.0/24",
    route_distinguisher="1.1.1.1:3",
    next_hop=NextHopVtep(vni=100777, vtep="1.1.1.1"),
    protocol="bgp",
    as_path="",
    metric=0,
    local_preference=100,
    communities=(),
    origin_protocol=None,
    origin_type="incomplete",
    tag=None,
)


def test_evpn_cost_equal() -> None:
    assert NxosValidator._diff_evpn_routes_cost(_NXOS_EVPN, _BF_EVPN) == []


def test_evpn_cost_network_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, network="10.0.0.0/8"), _BF_EVPN
    ) == [("network", math.inf)]


def test_evpn_cost_rd_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, route_distinguisher="9.9.9.9:3"), _BF_EVPN
    ) == [("route_distinguisher", math.inf)]


def test_evpn_cost_next_hop_ip_mismatch() -> None:
    bf = attr.evolve(_BF_EVPN, next_hop=NextHopVtep(vni=100777, vtep="2.2.2.2"))
    assert NxosValidator._diff_evpn_routes_cost(_NXOS_EVPN, bf) == [
        ("next_hop_ip", 10.0)
    ]


def test_evpn_cost_next_hop_ip_none_skipped() -> None:
    assert NxosValidator._diff_evpn_routes_cost(_NXOS_EVPN, _BF_EVPN) == []


def test_evpn_cost_metric_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, metric=5), _BF_EVPN
    ) == [("metric", 1.0)]


def test_evpn_cost_metric_none_treated_as_zero() -> None:
    assert (
        NxosValidator._diff_evpn_routes_cost(
            attr.evolve(_NXOS_EVPN, metric=None), _BF_EVPN
        )
        == []
    )


def test_evpn_cost_local_preference_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, local_preference=200), _BF_EVPN
    ) == [("local_preference", 1.0)]


def test_evpn_cost_as_path_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, as_path=(65001,)), _BF_EVPN
    ) == [("as_path", 1.0)]


def test_evpn_cost_origin_type_mismatch() -> None:
    assert NxosValidator._diff_evpn_routes_cost(
        attr.evolve(_NXOS_EVPN, origin_type="i"), _BF_EVPN
    ) == [("origin_type", 1.0)]


def test_evpn_cost_multiple_mismatches() -> None:
    nxos = attr.evolve(_NXOS_EVPN, metric=5, local_preference=200, origin_type="i")
    cost = NxosValidator._diff_evpn_routes_cost(nxos, _BF_EVPN)
    assert set(cost) == {
        ("metric", 1.0),
        ("local_preference", 1.0),
        ("origin_type", 1.0),
    }


def test_evpn_validate_non_best_path_skipped() -> None:
    nxos = attr.evolve(_NXOS_EVPN, best_path=False)
    assert NxosValidator._validate_evpn_rib_routes([nxos], []) == {}


def test_evpn_validate_matching() -> None:
    assert NxosValidator._validate_evpn_rib_routes([_NXOS_EVPN], [_BF_EVPN]) == {}


def test_evpn_validate_missing_from_batfish() -> None:
    result = NxosValidator._validate_evpn_rib_routes([_NXOS_EVPN], [])
    assert len(result) == 1


def test_evpn_validate_extra_in_batfish() -> None:
    result = NxosValidator._validate_evpn_rib_routes([], [_BF_EVPN])
    assert len(result) == 1


_REJECTED = "              ^\n% Invalid command at '^' marker.\n"


def _bgp_lab(tmp_path: Path, running_config: str) -> NxosValidator:
    show = tmp_path / "show" / "r1"
    show.mkdir(parents=True)
    (show / "show_ip_bgp_vrf_all.txt").write_text(_REJECTED)
    configs = tmp_path / "configs" / "r1"
    configs.mkdir(parents=True)
    (configs / "show_running-config.txt").write_text(running_config)
    return NxosValidator(show)


def test_get_bgp_rib_all_vrfs_feature_bgp_disabled(tmp_path: Path) -> None:
    validator = _bgp_lab(tmp_path, "hostname r1\nfeature ospf\n")
    assert validator._get_bgp_rib_all_vrfs() == []


def test_get_bgp_rib_all_vrfs_rejected_with_feature_bgp(tmp_path: Path) -> None:
    validator = _bgp_lab(tmp_path, "hostname r1\nfeature bgp\n")
    with pytest.raises(ParseException):
        validator._get_bgp_rib_all_vrfs()


def test_interface_mgmt_vrnetlab_bandwidth_ignored() -> None:
    nxos_interface = NxosInterface(
        name="mgmt0",
        admin=True,
        line=True,
        mtu=1500,
        bandwidth=65535000000,
        mode=None,
    )

    bf_interface = InterfaceProperties(
        name="mgmt0",
        access_vlan=None,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=1000000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="management",
    )
    assert NxosValidator._compare_interfaces(nxos_interface, bf_interface) == {}
    # Other mgmt0 bandwidth differences are still reported.
    other = attr.evolve(nxos_interface, bandwidth=100000000)
    assert NxosValidator._compare_interfaces(other, bf_interface) == {
        "bandwidth": "Batfish: 1000000000, NXOS: 100000000"
    }


def test_compute_next_hop_cost_vtep_without_evpn_marker() -> None:
    """NX-OS 10.3 prints an EVPN Type 5 route with a segment ID and tunnel ID
    but no "(evpn)" marker; it is still compared as a VTEP next hop."""
    nxos_route = NxosMainRibRoute(
        vrf="TENANT",
        network="10.100.0.2/32",
        protocol="ibgp",
        next_vrf="default",
        next_hop_ip="2.2.2.2",
        next_hop_int=None,
        admin=200,
        metric=0,
        tag=65000,
        evpn=False,
        segid=50999,
        tunnelid="2.2.2.2",
    )
    assert (
        NxosValidator.compute_next_hop_cost(
            nxos_route, NextHopVtep(vni=50999, vtep="2.2.2.2")
        )
        == []
    )
    assert NxosValidator.compute_next_hop_cost(nxos_route, NextHopIp(ip="2.2.2.2")) == [
        ("asymmetric vtep", 10.0)
    ]


def _bf_iface_portfast(name: str, portfast: bool | None) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=1000000000,
        description=None,
        mtu=1500,
        speed=1000000000,
        switchport=True,
        switchport_mode="ACCESS",
        vrf="default",
        spanning_tree_portfast=portfast,
    )


def test_compare_stp_edge() -> None:
    batfish_index = {
        "ethernet1/1": _bf_iface_portfast("Ethernet1/1", False),
        "ethernet1/2": _bf_iface_portfast("Ethernet1/2", True),
        "ethernet1/3": _bf_iface_portfast("Ethernet1/3", None),
        "ethernet1/4": _bf_iface_portfast("Ethernet1/4", True),
    }
    real_edge = {
        "Ethernet1/1": True,  # mismatch
        "Ethernet1/2": True,  # match
        "Ethernet1/3": False,  # None is not portfast: match
        "Ethernet1/4": False,  # mismatch
        "Ethernet1/5": True,  # not in Batfish: not compared here
    }
    assert NxosValidator._compare_stp_edge(real_edge, batfish_index) == {
        "ethernet1/1": {"spanning_tree_portfast": "Batfish: False, NXOS: edge=True"},
        "ethernet1/4": {"spanning_tree_portfast": "Batfish: True, NXOS: edge=False"},
    }


def test_validate_main_rib_routes_validates_hmm() -> None:
    # An HMM host route is validated like any other route: it matches Batfish's HmmRoute, whose
    # next hop is the SVI with no IP, and is reported when Batfish lacks it.
    nxos_hmm_route = NxosMainRibRoute(
        vrf="TENANT",
        network="10.10.10.11/32",
        protocol="hmm",
        next_vrf=None,
        next_hop_ip="10.10.10.11",
        next_hop_int="Vlan10",
        admin=190,
        metric=0,
        tag=None,
        evpn=False,
        segid=None,
        tunnelid=None,
    )
    batfish_hmm_route = MainRibRoute(
        vrf="TENANT",
        network="10.10.10.11/32",
        next_hop=NextHopInterface(interface="Vlan10"),
        protocol="hmm",
        metric=0,
        admin=190,
        tag=None,
    )
    assert (
        NxosValidator._validate_main_rib_routes([batfish_hmm_route], [nxos_hmm_route])
        == {}
    )
    assert NxosValidator._validate_main_rib_routes([], [nxos_hmm_route]) != {}


_EVPN_OUTPUT = """BGP routing table information for VRF default, address family L2VPN EVPN

   Network            Next Hop            Metric     LocPrf     Weight Path
Route Distinguisher: 1.1.1.1:3    (L3VNI 100777)
*>l[5]:[0]:[0]:[24]:[192.168.10.0]/224
                      1.1.1.1                  0        100      32768 ?
"""


def _evpn_lab(
    tmp_path: Path, output: str | None, running_config: str = "nv overlay evpn\n"
) -> NxosValidator:
    show = tmp_path / "show" / "r1"
    show.mkdir(parents=True)
    if output is not None:
        (show / "show_bgp_l2vpn_evpn.txt").write_text(output)
    configs = tmp_path / "configs" / "r1"
    configs.mkdir(parents=True)
    (configs / "show_running-config.txt").write_text(running_config)
    return NxosValidator(show)


def test_validate_evpn_rib_routes_batfish_empty(tmp_path: Path) -> None:
    failures = _evpn_lab(tmp_path, _EVPN_OUTPUT).validate_evpn_rib_routes([])
    assert len(failures) == 1


@pytest.mark.parametrize("output", ["", "\n"])
def test_validate_evpn_rib_routes_device_empty(tmp_path: Path, output: str) -> None:
    failures = _evpn_lab(tmp_path, output).validate_evpn_rib_routes([_BF_EVPN])
    assert len(failures) == 1


def test_validate_evpn_rib_routes_both_empty(tmp_path: Path) -> None:
    assert _evpn_lab(tmp_path, "").validate_evpn_rib_routes([]) == {}


def test_validate_evpn_rib_routes_not_collected(tmp_path: Path) -> None:
    assert _evpn_lab(tmp_path, None).validate_evpn_rib_routes([_BF_EVPN]) == {}


def test_validate_evpn_rib_routes_rejected_without_evpn(tmp_path: Path) -> None:
    validator = _evpn_lab(tmp_path, _REJECTED, "hostname r1\nfeature bgp\n")
    assert validator.validate_evpn_rib_routes([]) == {}
    assert len(validator.validate_evpn_rib_routes([_BF_EVPN])) == 1


def test_validate_evpn_rib_routes_rejected_with_evpn(tmp_path: Path) -> None:
    validator = _evpn_lab(tmp_path, _REJECTED)
    with pytest.raises(ParseException):
        validator.validate_evpn_rib_routes([])
