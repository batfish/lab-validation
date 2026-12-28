from lab_validation.parsers.fortios.commands.routes import (
    parse_get_router_info_bgp_network,
    parse_get_router_info_routing_table_all,
)
from lab_validation.parsers.fortios.models.routes import FortiosBgpRoute, FortiosRoute

# FortiOS 8.0.3, from snapshots/fortios_ebgp_ospf.
ROUTING_TABLE_8_0 = """\
Codes: K - kernel, C - connected, S - static, R - RIP, B - BGP
       O - OSPF, IA - OSPF inter area
       * - candidate default

Routing table for VRF=default(0)
S*      0.0.0.0/0 [10/0] via 172.20.20.1, port1, 00:00:59, [1/0]
C       10.0.12.0/30 is directly connected, port2, 00:00:48
O       10.255.0.3/32 [110/1] via 10.0.13.2, port3, 00:00:27, [1/0]
S       192.0.2.0/24 [10/0] is a summary, Null, 00:00:39, [1/0]
B       198.51.100.0/24 [20/0] via 10.0.12.2 (recursive is directly connected, port2), 00:00:36, [1/0]

"""

# FortiOS 6.4.4, from snapshots/fortios_first_basic.
ROUTING_TABLE_6_4 = """\
Codes: K - kernel, C - connected, S - static, R - RIP, B - BGP
       * - candidate default

Routing table for VRF=0
S*      0.0.0.0/0 [10/0] via 10.23.31.2, port3
C       10.12.12.0/30 is directly connected, port2
"""


def test_parse_routing_table_8_0() -> None:
    assert parse_get_router_info_routing_table_all(ROUTING_TABLE_8_0) == [
        FortiosRoute(
            vrf="0",
            network="0.0.0.0/0",
            protocol="static",
            admin=10,
            metric=0,
            next_hop_ip="172.20.20.1",
            next_hop_int="port1",
        ),
        FortiosRoute(
            vrf="0",
            network="10.0.12.0/30",
            protocol="connected",
            admin=0,
            metric=0,
            next_hop_ip=None,
            next_hop_int="port2",
        ),
        FortiosRoute(
            vrf="0",
            network="10.255.0.3/32",
            protocol="ospf",
            admin=110,
            metric=1,
            next_hop_ip="10.0.13.2",
            next_hop_int="port3",
        ),
        FortiosRoute(
            vrf="0",
            network="192.0.2.0/24",
            protocol="static",
            admin=10,
            metric=0,
            next_hop_ip=None,
            next_hop_int=None,
            discard=True,
        ),
        FortiosRoute(
            vrf="0",
            network="198.51.100.0/24",
            protocol="bgp",
            admin=20,
            metric=0,
            next_hop_ip="10.0.12.2",
            next_hop_int=None,
        ),
    ]


def test_parse_routing_table_6_4() -> None:
    routes = parse_get_router_info_routing_table_all(ROUTING_TABLE_6_4)
    assert [(r.vrf, r.network, r.next_hop_ip, r.next_hop_int) for r in routes] == [
        ("0", "0.0.0.0/0", "10.23.31.2", "port3"),
        ("0", "10.12.12.0/30", None, "port2"),
    ]


def test_parse_routing_table_ecmp_and_subtype() -> None:
    text = """\
Routing table for VRF=default(0)
O E2    10.9.0.0/16 [110/20] via 10.0.13.2, port3, 00:00:27, [1/0]
                    [110/20] via 10.0.14.2, port4, 00:00:27, [1/0]
"""
    routes = parse_get_router_info_routing_table_all(text)
    assert [(r.network, r.protocol, r.next_hop_ip) for r in routes] == [
        ("10.9.0.0/16", "ospfE2", "10.0.13.2"),
        ("10.9.0.0/16", "ospfE2", "10.0.14.2"),
    ]


def test_parse_routing_table_ipsec_tunnel() -> None:
    text = """\
Routing table for VRF=default(0)
S       10.1.0.0/27 [10/0] via 10.0.12.2 tunnel 10.0.12.2, 00:00:57, [1/0]
"""
    routes = parse_get_router_info_routing_table_all(text)
    assert [
        (r.network, r.protocol, r.admin, r.next_hop_ip, r.next_hop_int) for r in routes
    ] == [("10.1.0.0/27", "static", 10, "10.0.12.2", "10.0.12.2")]


def test_parse_routing_table_ipsec_tunnel_named() -> None:
    # The tunnel interface comes before "tunnel", and the peer's address after.
    text = """\
Routing table for VRF=default(0)
S       10.0.2.0/24 [10/0] via to_peer tunnel 10.0.12.2, 00:04:23, [1/0]
"""
    routes = parse_get_router_info_routing_table_all(text)
    assert [
        (r.network, r.protocol, r.admin, r.next_hop_ip, r.next_hop_int) for r in routes
    ] == [("10.0.2.0/24", "static", 10, "10.0.12.2", "to_peer")]


def test_parse_routing_table_unrecognized() -> None:
    import pytest

    with pytest.raises(ValueError):
        parse_get_router_info_routing_table_all(
            "Routing table for VRF=0\nS       10.0.0.0/8 [10/0] via tunnel1\n"
        )


BGP_NETWORK_8_0 = """\
Status codes: s suppressed, d damped, h history, * valid, > best, i - internal,
              S Stale
Origin codes: i - IGP, e - EGP, ? - incomplete

VRF default(0) BGP table version is 2, local router ID is 10.255.0.1
    Network          Next Hop            Metric     LocPrf Weight RouteTag Path
 *> 10.255.0.1/32    0.0.0.0                       100  32768        0 i <0/1>
 *> 192.0.2.0        0.0.0.0                            32768        0 ? <0/1>
 *> 198.51.100.0     10.0.12.2       0                      0        0 65002 i <0/1>

Total number of prefixes 3
"""


def test_parse_bgp_network() -> None:
    assert parse_get_router_info_bgp_network(BGP_NETWORK_8_0) == [
        FortiosBgpRoute(
            vrf="0",
            network="10.255.0.1/32",
            best=True,
            internal=False,
            next_hop_ip="0.0.0.0",
            metric=None,
            local_preference=100,
            weight=32768,
            as_path=(),
            origin="i",
        ),
        FortiosBgpRoute(
            vrf="0",
            network="192.0.2.0/24",
            best=True,
            internal=False,
            next_hop_ip="0.0.0.0",
            metric=None,
            local_preference=None,
            weight=32768,
            as_path=(),
            origin="?",
        ),
        FortiosBgpRoute(
            vrf="0",
            network="198.51.100.0/24",
            best=True,
            internal=False,
            next_hop_ip="10.0.12.2",
            metric=0,
            local_preference=None,
            weight=0,
            as_path=(65002,),
            origin="i",
        ),
    ]
