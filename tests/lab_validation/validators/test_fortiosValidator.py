from pathlib import Path

import attr
from pybatfish.datamodel import NextHopDiscard, NextHopInterface, NextHopIp

from lab_validation.parsers.fortios.models.interfaces import (
    FortiosInterface,
    FortiosPhysicalInterface,
)
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.FortiosValidator import (
    FortiosValidator,
    _compare_interfaces,
    _get_ip_str,
    _get_speed,
)


def test_get_speed() -> None:
    # bps
    assert _get_speed(speed=2, bru="bps") == 2

    # kbps
    assert _get_speed(speed=2, bru="kbps") == 2e3

    # Mbps
    assert _get_speed(speed=2, bru="Mbps") == 2e6

    # Gbps
    assert _get_speed(speed=2, bru="Gbps") == 2e9

    # Undefined
    assert _get_speed(speed=None, bru=None) is None


def test_get_ip_str() -> None:
    assert _get_ip_str("10.10.10.10", "255.255.255.252") == "10.10.10.10/30"
    assert _get_ip_str("192.168.0.1", "255.255.0.0") == "192.168.0.1/16"

    # Not set
    assert _get_ip_str("0.0.0.0", "0.0.0.0") is None
    assert _get_ip_str(None, None) is None


def test_compare_interface_equal() -> None:
    """Test interface comparison with equivalent, non-physical interface data."""
    vs_interface = FortiosInterface(
        name="ssl.root",
        mode=None,
        ip_addr="0.0.0.0",
        ip_mask="0.0.0.0",
        status="up",
        type="tunnel",
    )
    bf_interface = InterfaceProperties(
        name="ssl.root",
        access_vlan=None,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=10000000000.0,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    assert _compare_interfaces(vs_interface, None, bf_interface) == {}


def test_compare_interface_equal_physical() -> None:
    """Test interface comparison with equivalent, physical interface data."""

    # Equivalent interfaces that are up
    vs_interface = FortiosInterface(
        name="port1",
        mode="static",
        ip_addr="10.10.10.1",
        ip_mask="255.255.255.0",
        status="up",
        type="physical",
    )
    vs_physical_interface = FortiosPhysicalInterface(
        name="port1",
        mode="static",
        ip_addr="10.10.10.1",
        ip_mask="255.255.255.0",
        ipv6_addr="::/0",
        status="up",
        speed=10000,
        bit_rate_unit="Mbps",
        duplex="full",
    )

    bf_interface = InterfaceProperties(
        name="port1",
        access_vlan=None,
        active=True,
        all_prefixes=["10.10.10.1/24"],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=10000000000.0,  # 10 Gbps
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )

    assert _compare_interfaces(vs_interface, vs_physical_interface, bf_interface) == {}

    # Equivalent interfaces that are down
    vs_interface = FortiosInterface(
        name="port1",
        mode="static",
        ip_addr=None,
        ip_mask=None,
        status="down",
        type="physical",
    )
    vs_physical_interface = FortiosPhysicalInterface(
        name="port1",
        mode="static",
        ip_addr=None,
        ip_mask=None,
        ipv6_addr=None,
        status="down",
        speed=None,
        bit_rate_unit=None,
        duplex=None,
    )
    bf_interface = InterfaceProperties(
        name="port1",
        access_vlan=None,
        active=False,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=10000000,
        description=None,
        native_vlan=None,
        mtu=1500,
        speed=10000000000.0,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    assert _compare_interfaces(vs_interface, vs_physical_interface, bf_interface) == {}


def test_compare_interface_not_equal() -> None:
    """Test interface comparison with interface data that is not equivalent."""
    vs_interface = FortiosInterface(
        name="port1",
        mode="static",
        ip_addr="10.10.10.10",
        ip_mask="255.255.255.0",
        status="up",
        type="physical",
    )
    vs_physical_interface = FortiosPhysicalInterface(
        name="port1",
        mode="static",
        ip_addr="10.10.10.10",
        ip_mask="255.255.255.0",
        ipv6_addr="::/0",
        status="up",
        speed=1000,
        bit_rate_unit="bps",
        duplex="full",
    )

    bf_params_equal = {
        "name": "port1",
        "access_vlan": None,
        "active": True,
        "all_prefixes": ["10.10.10.10/24"],
        "allowed_vlans": None,
        "bandwidth": 10000000,
        "description": None,
        "native_vlan": None,
        "mtu": 1500,
        "speed": 1e3,
        "switchport": False,
        "switchport_mode": None,
        "vrf": "default",
    }

    # Universal interface data:
    # Mismatched active
    new_bf_params = {**bf_params_equal, "active": False}
    assert _compare_interfaces(
        vs_interface, vs_physical_interface, InterfaceProperties(**new_bf_params)
    ) == {"active": "Batfish: False, Fortios: status=up"}

    # Mismatched ip addresses
    new_bf_params = {**bf_params_equal, "all_prefixes": ["10.10.10.11/24"]}
    assert _compare_interfaces(
        vs_interface, vs_physical_interface, InterfaceProperties(**new_bf_params)
    ) == {"ipv4 address": "Batfish: ['10.10.10.11/24'], Fortios: 10.10.10.10/24"}

    # Physical-only interface data:
    # Mismatched speed
    new_bf_params = {**bf_params_equal, "speed": 1e4}
    assert _compare_interfaces(
        vs_interface, vs_physical_interface, InterfaceProperties(**new_bf_params)
    ) == {"speed": "Batfish: 10000.0, Fortios: 1000"}


def test_validate_interface_properties_skips_unmodeled(tmp_path: Path) -> None:
    """fortilink and vap-switch interfaces are not compared with Batfish."""
    (tmp_path / "get_system_interface.txt").write_text(
        """\
== [ port1 ]
name: port1   mode: static    ip: 10.0.12.1 255.255.255.252   status: up    netbios-forward: disable    type: physical   mtu-override: disable
== [ default-mesh ]
name: default-mesh   mode: static    ip: 0.0.0.0 0.0.0.0   status: up    netbios-forward: disable    type: vap-switch   mtu-override: disable
== [ fortilink ]
name: fortilink   mode: static    ip: 10.255.1.1 255.255.255.0   status: up    netbios-forward: disable    type: aggregate   mtu-override: disable
"""
    )
    (tmp_path / "get_system_interface_physical.txt").write_text(
        """\
== [onboard]
\t==[port1]
\t\tmode: static
\t\tip: 10.0.12.1 255.255.255.252
\t\tipv6: ::/0
\t\tstatus: up
\t\tspeed: 10000Mbps (Duplex: full)
"""
    )
    diffs = FortiosValidator(tmp_path).validate_interface_properties([], set())
    assert diffs.keys() == {"port1"}


def _main_rib_route(
    vrf: str, network: str, next_hop, protocol: str, admin: int, metric: int = 0
):
    return MainRibRoute(
        vrf=vrf,
        network=network,
        next_hop=next_hop,
        protocol=protocol,
        metric=metric,
        admin=admin,
        tag=None,
    )


ROUTING_TABLE = """\
Routing table for VRF=default(0)
C       10.0.12.0/30 is directly connected, port2, 00:00:20
S       192.0.2.0/24 [10/0] via 10.0.12.2, port2, 00:00:13, [1/0]
S       203.0.113.0/24 [10/0] is a summary, Null, 00:00:39, [1/0]
B       198.51.100.0/24 [20/0] via 10.0.12.2 (recursive is directly connected, port2), 00:00:36, [1/0]

Routing table for VRF=1
C       10.0.23.0/30 is directly connected, port3, 00:00:20
"""


def _matching_main_rib() -> list:
    return [
        _main_rib_route(
            "root:0",
            "10.0.12.0/30",
            NextHopInterface(interface="port2"),
            "connected",
            0,
        ),
        # FortiOS does not list local routes.
        _main_rib_route(
            "root:0", "10.0.12.1/32", NextHopInterface(interface="port2"), "local", 0
        ),
        _main_rib_route(
            "root:0",
            "192.0.2.0/24",
            NextHopInterface(interface="port2", ip="10.0.12.2"),
            "static",
            10,
        ),
        _main_rib_route("root:0", "203.0.113.0/24", NextHopDiscard(), "static", 10),
        _main_rib_route(
            "root:0", "198.51.100.0/24", NextHopIp(ip="10.0.12.2"), "bgp", 20
        ),
        _main_rib_route(
            "root:1",
            "10.0.23.0/30",
            NextHopInterface(interface="port3"),
            "connected",
            0,
        ),
    ]


def test_validate_main_rib_routes(tmp_path: Path) -> None:
    (tmp_path / "get_router_info_routing-table_all.txt").write_text(ROUTING_TABLE)
    validator = FortiosValidator(tmp_path)
    routes = _matching_main_rib()
    assert validator.validate_main_rib_routes(routes) == {}

    # A route in the wrong VRF is both missing and extra.
    wrong_vrf = routes[:-1] + [
        _main_rib_route(
            "root:0",
            "10.0.23.0/30",
            NextHopInterface(interface="port3"),
            "connected",
            0,
        )
    ]
    assert len(validator.validate_main_rib_routes(wrong_vrf)) == 2

    # The blackhole route must be a discard route.
    not_discard = [
        r
        if r.network != "203.0.113.0/24"
        else _main_rib_route(
            "root:0",
            "203.0.113.0/24",
            NextHopInterface(interface="port2", ip="10.0.12.2"),
            "static",
            10,
        )
        for r in routes
    ]
    assert validator.validate_main_rib_routes(not_discard)


BGP_NETWORK = """\
VRF default(0) BGP table version is 2, local router ID is 10.255.0.1
    Network          Next Hop            Metric     LocPrf Weight RouteTag Path
 *> 10.255.0.1/32    0.0.0.0                       100  32768        0 i <0/1>
 *> 198.51.100.0     10.0.12.2       0                      0        0 65002 i <0/1>
 *  203.0.113.0      10.0.13.2       0                      0        0 65003 i <0/1>
"""


def _bgp_rib_route(network: str, next_hop, as_path: str, weight: int):
    return BgpRibRoute(
        next_hop,
        vrf="root:0",
        network=network,
        protocol="bgp",
        as_path=as_path,
        metric=0,
        local_preference=100,
        communities=[],
        origin_protocol=None,
        origin_type="igp",
        weight=weight,
        tag=None,
    )


def test_validate_bgp_rib_routes(tmp_path: Path) -> None:
    (tmp_path / "get_router_info_bgp_network.txt").write_text(BGP_NETWORK)
    validator = FortiosValidator(tmp_path)
    # The non-best path is not compared. An omitted local preference is 100.
    routes = [
        _bgp_rib_route("10.255.0.1/32", NextHopDiscard(), "", 32768),
        _bgp_rib_route("198.51.100.0/24", NextHopIp(ip="10.0.12.2"), "65002", 0),
    ]
    assert validator.validate_bgp_rib_routes(routes) == {}
    assert validator.validate_bgp_rib_routes(routes[1:])


def test_validate_bgp_rib_routes_without_bgp_table(tmp_path: Path) -> None:
    # Snapshots collected before lab_builder have no BGP table.
    assert FortiosValidator(tmp_path).validate_bgp_rib_routes([]) == {}


def test_validate_main_rib_routes_multi_vdom(tmp_path: Path) -> None:
    """Each VDOM's routing table is in vdom_<name>_...; VRF n is <name>:n."""
    (tmp_path / "vdom_root_get_router_info_routing-table_all.txt").write_text(
        "Routing table for VRF=default(0)\n"
        "C       10.0.12.0/30 is directly connected, port2, 00:00:20\n"
    )
    (tmp_path / "vdom_vd2_get_router_info_routing-table_all.txt").write_text(
        "Routing table for VRF=default(0)\n"
        "C       10.0.23.0/30 is directly connected, port3, 00:00:20\n"
    )
    validator = FortiosValidator(tmp_path)
    routes = [
        _main_rib_route(
            "root:0",
            "10.0.12.0/30",
            NextHopInterface(interface="port2"),
            "connected",
            0,
        ),
        _main_rib_route(
            "vd2:0", "10.0.23.0/30", NextHopInterface(interface="port3"), "connected", 0
        ),
    ]
    assert validator.validate_main_rib_routes(routes) == {}

    swapped = [
        _main_rib_route(
            "vd2:0", "10.0.12.0/30", NextHopInterface(interface="port2"), "connected", 0
        ),
        routes[1],
    ]
    assert len(validator.validate_main_rib_routes(swapped)) == 2


def test_validate_bgp_rib_routes_multi_vdom(tmp_path: Path) -> None:
    (tmp_path / "vdom_vd2_get_router_info_bgp_network.txt").write_text(BGP_NETWORK)
    validator = FortiosValidator(tmp_path)
    routes = [
        attr.evolve(
            _bgp_rib_route("10.255.0.1/32", NextHopDiscard(), "", 32768), vrf="vd2:0"
        ),
        attr.evolve(
            _bgp_rib_route("198.51.100.0/24", NextHopIp(ip="10.0.12.2"), "65002", 0),
            vrf="vd2:0",
        ),
    ]
    assert validator.validate_bgp_rib_routes(routes) == {}


_IPSEC_FILE = "get_vpn_ipsec_tunnel_summary.txt"


def _ipsec_summary(name: str, total: int, up: int) -> str:
    return (
        f"'{name}'  10.0.12.2:0  selectors(total,up): {total}/{up}  "
        "rx(pkt,err): 0/0  tx(pkt,err): 0/0\n"
    )


def _ipsec_session(name: str) -> IpsecSession:
    return IpsecSession(tunnel_interface=name, status="IPSEC_SESSION_ESTABLISHED")


def test_validate_ipsec_sessions_partly_up(tmp_path: Path) -> None:
    (tmp_path / _IPSEC_FILE).write_text(_ipsec_summary("to_peer", 2, 1))
    validator = FortiosValidator(tmp_path)
    assert validator.validate_ipsec_sessions([_ipsec_session("to_peer")]) == {
        "IPsec tunnel to_peer": "device: 1 of 2 selectors up, "
        "Batfish: IPSEC_SESSION_ESTABLISHED"
    }


def test_validate_ipsec_sessions_no_selectors(tmp_path: Path) -> None:
    (tmp_path / _IPSEC_FILE).write_text(_ipsec_summary("to_peer", 0, 0))
    validator = FortiosValidator(tmp_path)
    assert validator.validate_ipsec_sessions([]) == {}


def test_validate_ipsec_sessions_vdoms(tmp_path: Path) -> None:
    (tmp_path / f"vdom_root_{_IPSEC_FILE}").write_text(_ipsec_summary("a", 1, 1))
    (tmp_path / f"vdom_vd2_{_IPSEC_FILE}").write_text(_ipsec_summary("b", 1, 1))
    validator = FortiosValidator(tmp_path)
    assert (
        validator.validate_ipsec_sessions([_ipsec_session("a"), _ipsec_session("b")])
        == {}
    )


def test_validate_ipsec_sessions_file(tmp_path: Path) -> None:
    validator = FortiosValidator(tmp_path)
    # Not collected.
    assert validator.validate_ipsec_sessions([]) is None
    # A FortiGate without IPsec tunnels.
    (tmp_path / _IPSEC_FILE).write_text("")
    assert validator.validate_ipsec_sessions([]) == {}
