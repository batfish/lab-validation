import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import attr
import pytest
from pybatfish.datamodel import NextHopDiscard, NextHopIp, NextHopVrf

from lab_validation.parsers.ios.models.bgp import IosBgpRoute
from lab_validation.parsers.ios.models.routes import IosIpRoute
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.batfish_models.undefined_references import (
    UndefinedReference,
)
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.IosValidator import IosValidator


def test_bgp_equal() -> None:
    bf = BgpRibRoute(
        weight=0,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopIp(ip="2.2.2.2"),
        protocol="IBGP",
        as_path="1 2",
        metric=5,
        local_preference=100,
        communities=["1", "2", "3"],
        origin_protocol=None,
        origin_type="egp",
        tag=None,
    )
    ios = IosBgpRoute(
        network="1.2.3.4/20",
        next_hop_ip="2.2.2.2",
        best_path=True,
        metric=5,
        local_preference=100,
        weight=0,
        as_path=(1, 2),
        origin_type="e",
    )
    assert IosValidator._diff_bgp_routes_cost(("default", ios), bf) == []


def test_bgp_equal_local_routes() -> None:
    bf = BgpRibRoute(
        weight=32768,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopDiscard(),
        protocol="IBGP",
        as_path="",
        metric=0,
        local_preference=100,
        communities=(),
        origin_protocol="connected",
        origin_type="incomplete",
        tag=None,
    )
    ios = IosBgpRoute(
        network="1.2.3.4/20",
        next_hop_ip="0.0.0.0",
        best_path=True,
        metric=0,
        local_preference=100,
        weight=32768,
        as_path=(),
        origin_type="?",
    )
    assert IosValidator._diff_bgp_routes_cost(("default", ios), bf) == []


def test_bgp_not_equal() -> None:
    """Test when the routes don't match."""
    bf = BgpRibRoute(
        weight=0,
        vrf="default",
        network="1.2.3.4/20",
        next_hop=NextHopIp(ip="2.2.2.2"),
        protocol="IBGP",
        as_path="1 2",
        metric=5,
        local_preference=100,
        communities=["1", "2", "3"],
        origin_protocol=None,
        origin_type="egp",
        tag=None,
    )
    ios = IosBgpRoute(
        network="1.2.3.4/20",
        next_hop_ip="2.2.2.2",
        best_path=True,
        metric=6,
        local_preference=101,
        weight=1,
        as_path=(1, 2, 3),
        origin_type="i",
    )
    # 5 mismatches: metric, local_preference, weight, as_path, origin_type
    result = IosValidator._diff_bgp_routes_cost(("default", ios), bf)
    assert len(result) == 5


def test_origin_types() -> None:
    assert IosValidator._bgp_origin_type_compatible("igp", "i")
    assert not IosValidator._bgp_origin_type_compatible("igp", "e")
    assert not IosValidator._bgp_origin_type_compatible("igp", "?")
    assert IosValidator._bgp_origin_type_compatible("egp", "e")
    assert not IosValidator._bgp_origin_type_compatible("egp", "i")
    assert not IosValidator._bgp_origin_type_compatible("egp", "?")
    assert IosValidator._bgp_origin_type_compatible("incomplete", "?")
    assert not IosValidator._bgp_origin_type_compatible("incomplete", "e")
    assert not IosValidator._bgp_origin_type_compatible("incomplete", "i")


def test_interface_props_equal() -> None:
    bf = InterfaceProperties(
        name="GigabitEthernet0",
        access_vlan=None,
        active=True,
        all_prefixes=["1.2.3.4/24"],
        allowed_vlans=None,
        bandwidth=int(1e9),
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000000000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    ios = {
        "arp_timeout": "04:00:00",
        "arp_type": "arpa",
        "auto_negotiate": True,
        "bandwidth": 1000000,
        "delay": 10,
        "duplex_mode": "full",
        "enabled": True,
        "admin_up": True,
        "encapsulations": {"encapsulation": "arpa"},
        "flow_control": {"receive": False, "send": False},
        "ipv4": {"1.2.3.4/24": {"ip": "1.2.3.4", "prefix_length": "24"}},
        "keepalive": 10,
        "last_input": "00:00:00",
        "last_output": "00:00:18",
        "line_protocol": "up",
        "link_type": "auto",
        "mac_address": "0cef.e6a2.dd00",
        "media_type": "RJ45",
        "mtu": 1500,
        "oper_status": "up",
        "output_hang": "never",
        "phys_address": "0cef.e6a2.dd00",
        "port_channel": {"port_channel_member": False},
        "port_speed": 1e9,
        "reliability": "255/255",
        "rxload": "1/255",
        "txload": "1/255",
        "type": "CSR vNIC",
    }
    assert IosValidator._compare_interfaces(ios, bf) == {}


def test_interface_props_not_equal() -> None:
    bf = InterfaceProperties(
        name="GigabitEthernet0",
        access_vlan=None,
        active=False,
        all_prefixes=["1.2.3.4/25"],
        allowed_vlans=None,
        bandwidth=int(1e8),
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=1000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    ios = {
        "arp_timeout": "04:00:00",
        "arp_type": "arpa",
        "auto_negotiate": True,
        "bandwidth": 1000000,
        "delay": 10,
        "duplex_mode": "full",
        "enabled": True,
        "admin_up": True,
        "encapsulations": {"encapsulation": "arpa"},
        "flow_control": {"receive": False, "send": False},
        "ipv4": {"1.2.3.4/24": {"ip": "1.2.3.4", "prefix_length": "24"}},
        "keepalive": 10,
        "last_input": "00:00:00",
        "last_output": "00:00:18",
        "line_protocol": "up",
        "link_type": "auto",
        "mac_address": "0cef.e6a2.dd00",
        "media_type": "RJ45",
        "mtu": 1500,
        "oper_status": "up",
        "output_hang": "never",
        "phys_address": "0cef.e6a2.dd00",
        "port_channel": {"port_channel_member": False},
        "port_speed": 1e9,
        "reliability": "255/255",
        "rxload": "1/255",
        "txload": "1/255",
        "type": "CSR vNIC",
    }
    assert IosValidator._compare_interfaces(ios, bf) == {
        "active": "Batfish: False, IOS: True",
        "bandwidth": "Batfish: 100000000, IOS: 1000000000",
        "ipv4 address": "Batfish: ['1.2.3.4/25'], IOS: ['1.2.3.4/24']",
        "speed": "Batfish: 1000, IOS: 1000000000.0",
    }


def test_diff_routes_cost_nhint_dynamic() -> None:
    expected_route = IosIpRoute(
        network="2.2.2.0/24",
        protocol="connected",
        next_hop_ip="3.4.5.6",
        next_hop_int=None,
        admin=1,
        metric=0,
        vrf="vrf",
    )
    batfish_route = MainRibRoute(
        vrf="vrf",
        network="2.2.2.0/24",
        next_hop=NextHopIp(ip="1.2.3.4"),
        protocol="connected",
        tag=None,
        metric=0,
        admin=1,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == [
        ("next_hop_ip", 1.0)
    ]  # next hop IP


def test_compat_routes_null() -> None:
    expected_route = IosIpRoute(
        network="2.2.2.0/24",
        protocol="static",
        next_hop_ip=None,
        next_hop_int="Null0",
        admin=0,
        metric=0,
        vrf="vrf",
    )
    batfish_route = MainRibRoute(
        vrf="vrf",
        network="2.2.2.0/24",
        next_hop=NextHopDiscard(),
        protocol="static",
        tag=None,
        metric=0,
        admin=0,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == []


def test_diff_routes_cost_null() -> None:
    expected_route = IosIpRoute(
        network="2.2.2.0/24",
        protocol="static",
        next_hop_ip=None,
        next_hop_int="Ethernet1",
        admin=0,
        metric=0,
        vrf="vrf",
    )
    batfish_route = MainRibRoute(
        vrf="vrf",
        network="2.2.2.0/24",
        next_hop=NextHopDiscard(),
        protocol="static",
        tag=None,
        metric=0,
        admin=0,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == [
        ("next_hop", 10.0)
    ]  # only one side null


def test_diff_routes_cost_nhint_ignore() -> None:
    expected_route = IosIpRoute(
        network="2.2.2.0/24",
        protocol="bgp",
        next_hop_ip="1.2.3.4",
        next_hop_int="iface1",  # will be ignored
        admin=1,
        metric=0,
        vrf="vrf",
    )
    batfish_route = MainRibRoute(
        vrf="vrf",
        network="2.2.2.0/24",
        next_hop=NextHopIp(ip="1.2.3.4"),
        protocol="bgp",
        tag=None,
        metric=0,
        admin=1,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == []


def test_diff_routes_cost_skip_ibgp_comparision() -> None:
    """
    Test skipping when real_data protocol is `bgp` & batfish protocol is `ibgp`
    """
    expected_route = IosIpRoute(
        network="2.2.2.0/24",
        protocol="bgp",
        next_hop_ip="1.2.3.4",
        next_hop_int=None,
        admin=200,
        metric=0,
        vrf="default",
    )
    batfish_route = MainRibRoute(
        vrf="default",
        network="2.2.2.0/24",
        next_hop=NextHopIp(ip="1.2.3.4"),
        protocol="ibgp",
        tag=None,
        metric=0,
        admin=200,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == []


def test_diff_routes_cost_route_in_multiple_vrf() -> None:
    """
    Test that route in different vrf return math.inf
    """
    expected_route = IosIpRoute(
        network="192.168.122.0/24",
        protocol="bgp",
        next_hop_ip="10.34.31.2",
        next_hop_int=None,
        admin=20,
        metric=0,
        vrf="d2_ce",
    )
    batfish_route = MainRibRoute(
        vrf="d4_shared",
        network="192.168.122.0/24",
        next_hop=NextHopIp(ip="10.34.31.2"),
        protocol="bgp",
        tag=None,
        metric=0,
        admin=20,
    )
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == [
        ("vrf", math.inf)
    ]


def _leaked_route(source_vrf: str | None) -> IosIpRoute:
    return IosIpRoute(
        network="192.168.122.0/24",
        protocol="bgp",
        next_hop_ip="10.12.11.1",
        next_hop_int=None,
        admin=20,
        metric=0,
        vrf="vrf4",
        source_vrf=source_vrf,
    )


def _next_hop_vrf_route(vrf: str) -> MainRibRoute:
    return MainRibRoute(
        vrf="vrf4",
        network="192.168.122.0/24",
        next_hop=NextHopVrf(vrf=vrf),
        protocol="bgp",
        tag=None,
        metric=0,
        admin=20,
    )


def test_diff_routes_cost_next_hop_vrf_matches_source_vrf() -> None:
    """A leaked route matches NextHopVrf of the VRF IOS shows in parentheses."""
    assert (
        IosValidator._diff_routes_cost(
            _leaked_route("vrf3"), _next_hop_vrf_route("vrf3")
        )
        == []
    )


def test_diff_routes_cost_next_hop_vrf_mismatch() -> None:
    """NextHopVrf of a VRF other than the source VRF is a difference."""
    expected = [("next_hop_vrf", 5.0)]
    assert (
        IosValidator._diff_routes_cost(
            _leaked_route("vrf3"), _next_hop_vrf_route("vrf5")
        )
        == expected
    )
    # Not leaked according to IOS, but Batfish says it is.
    assert (
        IosValidator._diff_routes_cost(_leaked_route(None), _next_hop_vrf_route("vrf4"))
        == expected
    )


def test_with_leaked_source_vrf() -> None:
    """Source VRF of a leaked connected route is the VRF of its interface."""
    route = IosIpRoute(
        network="192.168.123.3/32",
        protocol="bgp",
        next_hop_ip=None,
        next_hop_int="Loopback1231",
        admin=0,
        metric=0,
        vrf="vrf4",
    )
    iface_vrfs = {"loopback1231": "vrf3", "loopback1232": "vrf4"}
    assert IosValidator._with_leaked_source_vrf(route, iface_vrfs).source_vrf == "vrf3"
    # Interface in the route's own VRF: not leaked.
    local = IosIpRoute(
        network="192.168.123.4/32",
        protocol="connected",
        next_hop_ip=None,
        next_hop_int="Loopback1232",
        admin=0,
        metric=0,
        vrf="vrf4",
    )
    assert IosValidator._with_leaked_source_vrf(local, iface_vrfs) is local
    # Source VRF already known from the route's text.
    known = _leaked_route("vrf3")
    assert IosValidator._with_leaked_source_vrf(known, iface_vrfs) is known


def test_ospf_summary_ignores_ad_and_metric() -> None:
    expected_route = IosIpRoute(
        network="192.168.122.0/24",
        protocol="ospfIS",
        next_hop_ip=None,
        next_hop_int="Null0",
        admin=0,
        metric=0,
        vrf="d2_ce",
    )
    batfish_route = MainRibRoute(
        vrf="d2_ce",
        network="192.168.122.0/24",
        next_hop=NextHopDiscard(),
        protocol="ospfIS",
        tag=None,
        metric=7,
        admin=20,
    )
    # Ignore different admin, metric
    assert IosValidator._diff_routes_cost(expected_route, batfish_route) == []


def test_compute_protocol_cost() -> None:
    result = IosValidator.compute_protocol_cost("bgp", "ibgp")
    assert result == []

    result = IosValidator.compute_protocol_cost("bgp", "aggregate")
    assert result == []

    result = IosValidator.compute_protocol_cost("ospf", "ospfE1")
    assert result == [("protocol", 1.0)]

    result = IosValidator.compute_protocol_cost("eigrp", "eigrpEX")
    assert result == [("protocol", 1.0)]

    result = IosValidator.compute_protocol_cost("bgp", "ospf")
    assert result == [("protocol", math.inf)]


def test_undefined_references_device_defined_acl(tmp_path) -> None:
    (tmp_path / "show_ip_access-lists.txt").write_text(
        "Extended IP access list meraki-fqdn-dns\n"
    )
    refs = [
        UndefinedReference(
            struct_type="ipv4 acl",
            ref_name="meraki-fqdn-dns",
            context="route-map match ipv4 access-list",
        ),
        # Undefined on the device too.
        UndefinedReference(
            struct_type="ipv4 acl",
            ref_name="NO_SUCH_ACL",
            context="route-map match ipv4 access-list",
        ),
        # Not an IPv4 access list.
        UndefinedReference(
            struct_type="route-map",
            ref_name="meraki-fqdn-dns",
            context="bgp inbound route-map",
        ),
    ]
    result = IosValidator(tmp_path).validate_undefined_references(refs)
    assert result is not None
    assert list(result) == ["meraki-fqdn-dns"]
    assert len(result["meraki-fqdn-dns"]) == 1


def test_undefined_references_no_device_data(tmp_path) -> None:
    assert IosValidator(tmp_path).validate_undefined_references([]) is None


def test_unused_structures_local_policy_route_map(tmp_path) -> None:
    (tmp_path / "show_ip_local_policy.txt").write_text(
        "Local policy routing is enabled, using route map PBR-LOCAL\n"
        "route-map PBR-LOCAL, permit, sequence 15\n"
    )
    structs = [
        UnusedStructure(struct_type="route-map", struct_name="PBR-LOCAL"),
        UnusedStructure(struct_type="route-map", struct_name="UNUSED-RM"),
        UnusedStructure(
            struct_type="extended ipv4 access-list", struct_name="PBR-LOCAL"
        ),
    ]
    result = IosValidator(tmp_path).validate_unused_structures(structs)
    assert result is not None
    assert list(result) == ["PBR-LOCAL"]
    assert len(result["PBR-LOCAL"]) == 1


def test_unused_structures_local_policy_disabled(tmp_path) -> None:
    (tmp_path / "show_ip_local_policy.txt").write_text(
        "Local policy routing is disabled\n"
    )
    structs = [UnusedStructure(struct_type="route-map", struct_name="UNUSED-RM")]
    assert IosValidator(tmp_path).validate_unused_structures(structs) == {}


def test_unused_structures_no_device_data(tmp_path) -> None:
    assert IosValidator(tmp_path).validate_unused_structures([]) is None


def test_get_bgp_rib_all_vrfs_default_local_preference(tmp_path: Path) -> None:
    """IOS prints a blank LocPrf for a path that takes the node's default."""
    show = tmp_path / "show" / "r1"
    show.mkdir(parents=True)
    (show / "show_ip_bgp_all.txt").write_text(
        """For address family: IPv4 Unicast

BGP table version is 4, local router ID is 10.0.12.1
Status codes: s suppressed, d damped, h history, * valid, > best, i - internal,
              r RIB-failure, S Stale, m multipath, b backup-path, f RT-Filter,
              x best-external, a additional-path, c RIB-compressed,
              t secondary path, L long-lived-stale,
Origin codes: i - IGP, e - EGP, ? - incomplete
RPKI validation codes: V valid, I invalid, N Not found

     Network          Next Hop            Metric LocPrf Weight Path
 *>   192.168.1.0      0.0.0.0                  0         32768 i
 *>i  192.168.2.0      10.0.12.2                0    100      0 i
"""
    )
    config = tmp_path / "configs" / "r1"
    config.mkdir(parents=True)
    (config / "show_running-config.txt").write_text(
        "router bgp 65001\n bgp default local-preference 200\n"
    )

    routes = IosValidator(show)._get_bgp_rib_all_vrfs()
    assert [r.local_preference for _, r in routes] == [200, 100]


def _crypto_sessions(*sessions: tuple[str, str]) -> str:
    return "Crypto session current status\n" + "".join(
        f"\nInterface: {interface}\nSession status: {status}\n"
        for interface, status in sessions
    )


def test_validate_ipsec_sessions(tmp_path: Path) -> None:
    (tmp_path / "show_crypto_session_detail.txt").write_text(
        _crypto_sessions(
            ("Tunnel0", "UP-ACTIVE"),
            ("Tunnel1", "UP-NO-IKE"),
            ("Tunnel2", "UP-IDLE"),
            ("Tunnel3", "DOWN"),
            ("Tunnel3", "UP-ACTIVE"),
            ("GigabitEthernet2", "UP-ACTIVE"),
            ("(unknown)", "DOWN-NEGOTIATING"),
        )
    )
    batfish = [
        IpsecSession(tunnel_interface=name, status="IPSEC_SESSION_ESTABLISHED")
        for name in ("Tunnel0", "Tunnel1", "Tunnel2", "Tunnel3")
    ]
    assert IosValidator(tmp_path).validate_ipsec_sessions(batfish) == {
        "IPsec tunnel Tunnel2": "device: UP-IDLE, Batfish: IPSEC_SESSION_ESTABLISHED"
    }


def test_validate_ipsec_sessions_not_collected(tmp_path: Path) -> None:
    assert IosValidator(tmp_path).validate_ipsec_sessions([]) is None


_BGP_DETAIL = """For address family: IPv4 Unicast

BGP routing table entry for 192.168.3.0/24, version 2
  Paths: (2 available, best #1, table default)
  Not advertised to any peer
  Refresh Epoch 1
  65003
    10.0.13.3 from 10.0.13.3 (3.3.3.3)
      Origin IGP, metric 0, localpref 200, valid, external, best
      Community: 4259971172 no-export
      Extended Community: RT:65003:11
      rx pathid: 0, tx pathid: 0x0
  Refresh Epoch 1
  65003, (received-only)
    10.0.13.3 from 10.0.13.3 (3.3.3.3)
      Origin IGP, metric 0, localpref 100, valid, external
      rx pathid: 0, tx pathid: 0
"""


def _bgp_detail_routes(
    tmp_path: Path, text: str = _BGP_DETAIL
) -> Sequence[tuple[str, IosBgpRoute]]:
    (tmp_path / "show_ip_bgp_all_detail.txt").write_text(text)
    # The detail file is read in place of the table.
    (tmp_path / "show_ip_bgp_all.txt").write_text("not read")
    return IosValidator(tmp_path)._get_bgp_rib_all_vrfs()


def _batfish_bgp_route() -> BgpRibRoute:
    return BgpRibRoute(
        vrf="default",
        network="192.168.3.0/24",
        next_hop=NextHopIp("10.0.13.3"),
        protocol="bgp",
        as_path="65003",
        metric=0,
        local_preference=200,
        # Batfish has extended communities here too.
        communities=["65002:100", "65535:65281", "2:65003:11"],
        origin_protocol=None,
        origin_type="igp",
        weight=0,
        tag=None,
        originator_id="3.3.3.3",
    )


def test_get_bgp_rib_all_vrfs_detail(tmp_path: Path) -> None:
    assert _bgp_detail_routes(tmp_path) == [
        (
            "default",
            IosBgpRoute(
                network="192.168.3.0/24",
                next_hop_ip="10.0.13.3",
                best_path=True,
                metric=0,
                local_preference=200,
                weight=0,
                as_path=(65003,),
                origin_type="i",
                communities=frozenset({"65002:100", "65535:65281"}),
                originator_id="3.3.3.3",
            ),
        )
    ]


@pytest.mark.parametrize(
    "change,failed",
    [
        ({}, []),
        ({"communities": ["65535:65281"]}, ["communities"]),
        (
            {"communities": ["65002:100", "65535:65281", "1:1"]},
            ["communities"],
        ),
        ({"originator_id": "4.4.4.4"}, ["originator_id"]),
        ({"local_preference": 100}, ["local_preference"]),
    ],
)
def test_diff_bgp_routes_cost_detail(
    tmp_path: Path, change: dict[str, Any], failed: list[str]
) -> None:
    (route,) = _bgp_detail_routes(tmp_path)
    batfish = attr.evolve(_batfish_bgp_route(), **change)
    assert [k for k, _ in IosValidator._diff_bgp_routes_cost(route, batfish)] == failed


@pytest.mark.parametrize(
    "peer,originator_id", [("0.0.0.0", None), ("10.0.0.2", "1.1.1.1")]
)
def test_get_bgp_rib_all_vrfs_imported_originator(
    tmp_path: Path, peer: str, originator_id: str | None
) -> None:
    text = f"""For address family: VPNv4 Unicast

Route Distinguisher: 1:1 (default for vrf red)
BGP routing table entry for 1:1:10.0.0.0/24, version 2
  Paths: (1 available, best #1, table red)
  Refresh Epoch 1
  Local, imported path from 1:2:10.0.0.0/24 (blue)
    10.0.0.2 (via vrf blue) (via blue) from {peer} (1.1.1.1)
      Origin incomplete, localpref 100, valid, external, best
"""
    ((vrf, route),) = _bgp_detail_routes(tmp_path, text)
    assert (vrf, route.network) == ("red", "10.0.0.0/24")
    assert route.originator_id == originator_id


def test_get_bgp_rib_all_vrfs_detail_bgp_not_active(tmp_path: Path) -> None:
    assert _bgp_detail_routes(tmp_path, "% BGP not active\n") == []


def test_get_bgp_rib_all_vrfs_detail_rejected_command(tmp_path: Path) -> None:
    with pytest.raises(AssertionError):
        _bgp_detail_routes(tmp_path, "% Invalid input detected at '^' marker.\n")


def test_get_bgp_rib_all_vrfs_detail_unknown_community(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unrecognized community 'other'"):
        _bgp_detail_routes(tmp_path, _BGP_DETAIL.replace("no-export", "other"))


def test_diff_bgp_routes_cost_table_ignores_communities(tmp_path: Path) -> None:
    (route,) = _bgp_detail_routes(tmp_path)
    table_route = attr.evolve(route[1], communities=None, originator_id=None)
    batfish = attr.evolve(_batfish_bgp_route(), originator_id="4.4.4.4")
    assert IosValidator._diff_bgp_routes_cost(("default", table_route), batfish) == []


@pytest.mark.parametrize(
    "device,batfish,expected",
    [
        # Batfish prints an AS_SET of one AS with no braces.
        ("64512 {65003}", "64512 65003", (64512, 65003)),
        ("64512 {65003,65004}", "64512 {65003,65004}", (64512, (65003, 65004))),
    ],
)
def test_get_bgp_rib_all_vrfs_detail_as_set(
    tmp_path: Path, device: str, batfish: str, expected: tuple[Any, ...]
) -> None:
    text = _BGP_DETAIL.replace(
        "  65003\n", f"  {device}, (aggregated by 64512 10.0.1.1)\n", 1
    )
    (route,) = _bgp_detail_routes(tmp_path, text)
    assert route[1].as_path == expected
    bf = attr.evolve(_batfish_bgp_route(), as_path=batfish)
    assert [k for k, _ in IosValidator._diff_bgp_routes_cost(route, bf)] == []
