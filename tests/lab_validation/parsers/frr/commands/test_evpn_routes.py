from lab_validation.parsers.frr.commands.evpn_routes import (
    parse_show_bgp_l2vpn_evpn_route_type_prefix,
)
from lab_validation.parsers.frr.models.routes import FrrEvpnType5Route

_TEXT = """\
BGP table version is 2, local router ID is 10.255.0.2
EVPN type-5 prefix: [5]:[EthTag]:[IPlen]:[IP]

   Network          Next Hop            Metric LocPrf Weight Path
                    Extended Community
Route Distinguisher: 10.255.0.1:4
 *>i [5]:[0]:[26]:[192.0.2.0] RD 10.255.0.1:4
                    10.255.0.1              50    200      0 65101 65101 i
                    RT:65101:999 RT:65101:104001 ET:8 Rmac:4a:1f:f0:68:19:c0
 * i [5]:[0]:[26]:[192.0.2.0] RD 10.255.0.1:4
                    10.255.0.3                    100      0 ?
                    RT:65101:104001 ET:8

Displayed 1 prefixes (2 paths) (of requested type)
"""


def test_parse_evpn_type5_routes() -> None:
    first = FrrEvpnType5Route(
        route_distinguisher="10.255.0.1:4",
        network="192.0.2.0/26",
        is_valid=True,
        is_bestpath=True,
        is_multipath=False,
        is_internal=True,
        next_hop_ip="10.255.0.1",
        metric=50,
        local_preference=200,
        weight=0,
        as_path=(65101, 65101),
        origin_type="igp",
        route_targets=frozenset({"65101:999", "65101:104001"}),
    )
    second = FrrEvpnType5Route(
        route_distinguisher="10.255.0.1:4",
        network="192.0.2.0/26",
        is_valid=True,
        is_bestpath=False,
        is_multipath=False,
        is_internal=True,
        next_hop_ip="10.255.0.3",
        metric=0,
        local_preference=100,
        weight=0,
        as_path=(),
        origin_type="incomplete",
        route_targets=frozenset({"65101:104001"}),
    )

    assert parse_show_bgp_l2vpn_evpn_route_type_prefix(_TEXT) == [first, second]


def test_parse_no_routes() -> None:
    assert parse_show_bgp_l2vpn_evpn_route_type_prefix("No EVPN prefixes\n") == []
