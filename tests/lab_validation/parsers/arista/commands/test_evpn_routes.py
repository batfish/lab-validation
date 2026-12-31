import pytest

from lab_validation.parsers.arista.commands.evpn_routes import (
    _get_as_path,
    parse_show_bgp_evpn_json,
)
from lab_validation.parsers.arista.models.routes import AristaEvpnRoute


def test_parse_show_bgp_evpn_json() -> None:
    text = """

{
    "routerId": "1.1.1.3",
    "vrf": "default",
    "asn": 65001,
    "evpnRoutes": {
        "RD: 2.2.2.2:4001 ip-prefix 192.168.61.8/32": {
            "totalPaths": 2,
            "routeKeyDetail": {
                "ipGenPrefix": "192.168.61.8/32",
                "rd": "2.2.2.2:4001",
                "nlriType": "ip-prefix"
            },
            "evpnRoutePaths": [
                {
                    "asPathEntry": {
                        "asPath": "65000 65100 65200 i",
                        "asPathType": "External"
                    },
                    "localPreference": 100,
                    "weight": 0,
                    "nextHop": "2.2.2.2",
                    "routeType": {
                        "atomicAggregator": false,
                        "origin": "Igp",
                        "localAgg": false,
                        "waitForConvergence": false,
                        "suppressed": false,
                        "queued": false,
                        "valid": true,
                        "ecmpContributor": false,
                        "active": true,
                        "stale": false,
                        "ecmp": false,
                        "backup": false,
                        "ecmpHead": false
                    }
                },
                {
                    "asPathEntry": {
                        "asPath": "65000 65100 i",
                        "asPathType": "Internal"
                    },
                    "localPreference": 10,
                    "weight": 20,
                    "nextHop": "3.2.2.2",
                    "routeType": {
                        "atomicAggregator": false,
                        "origin": "Igp",
                        "localAgg": false,
                        "waitForConvergence": false,
                        "suppressed": false,
                        "queued": false,
                        "valid": true,
                        "ecmpContributor": false,
                        "active": false,
                        "stale": false,
                        "ecmp": false,
                        "backup": false,
                        "ecmpHead": false
                    }
                }
            ]
        },
        "RD: 3.2.2.2:4001 ip-prefix 100.100.100.100/32": {
            "totalPaths": 2,
            "routeKeyDetail": {
                "ipGenPrefix": "100.100.100.100/32",
                "rd": "3.2.2.2:4001",
                "nlriType": "ip-prefix"
            },
            "evpnRoutePaths": [
                {
                    "asPathEntry": {
                        "asPath": "65000 i",
                        "asPathType": "External"
                    },
                    "localPreference": 100,
                    "weight": 0,
                    "nextHop": "",
                    "routeType": {
                        "atomicAggregator": false,
                        "origin": "Igp",
                        "localAgg": false,
                        "waitForConvergence": false,
                        "suppressed": false,
                        "queued": false,
                        "valid": true,
                        "ecmpContributor": false,
                        "active": true,
                        "stale": false,
                        "ecmp": false,
                        "backup": false,
                        "ecmpHead": false
                    }
                }
            ]
        }
    }
}

"""

    routes = parse_show_bgp_evpn_json(text)
    assert routes == [
        AristaEvpnRoute(
            vrf="default",
            network="192.168.61.8/32",
            as_path=(65000, 65100, 65200),
            as_path_type="External",
            local_preference=100,
            weight=0,
            next_hop_ip="2.2.2.2",
            is_active=True,
            route_distinguisher="2.2.2.2:4001",
            origin="Igp",
            origin_protocol="bgp",
        ),
        AristaEvpnRoute(
            vrf="default",
            network="192.168.61.8/32",
            as_path=(65000, 65100),
            as_path_type="Internal",
            local_preference=10,
            weight=20,
            next_hop_ip="3.2.2.2",
            is_active=False,
            route_distinguisher="2.2.2.2:4001",
            origin="Igp",
            origin_protocol="ibgp",
        ),
        AristaEvpnRoute(
            vrf="default",
            network="100.100.100.100/32",
            as_path=(65000,),
            as_path_type="External",
            local_preference=100,
            weight=0,
            next_hop_ip=None,
            is_active=True,
            route_distinguisher="3.2.2.2:4001",
            origin="Igp",
            origin_protocol="bgp",
        ),
    ]


def test_get_as_path() -> None:
    assert _get_as_path("i") == ()
    assert _get_as_path("65101 i") == (65101,)
    assert _get_as_path("65101 e") == (65101,)
    assert _get_as_path("65101 65102 ?") == (65101, 65102)
    assert _get_as_path("65000.1 65101 i") == (4259840001, 65101)
    assert _get_as_path("(65001.2) 65000.1 i") == ((4259905538,), 4259840001)


def _imet_path(next_hop: str) -> str:
    return (
        '{"asPathEntry": {"asPath": "i", "asPathType": "Local"}, "weight": 0,'
        f' "nextHop": "{next_hop}",'
        ' "routeType": {"origin": "Igp", "valid": true, "active": true}}'
    )


def test_parse_show_bgp_evpn_json_imet_ethernet_tag() -> None:
    """A vlan-aware-bundle's type 3 routes under one RD differ only in their
    Ethernet tag, which EOS sets to the VNI; both are kept and told apart."""
    text = (
        '{"vrf": "default", "evpnRoutes": {'
        '"RD: 10.255.0.1:1 imet 10010 10.255.0.1": {"routeKeyDetail": {"eti": 10010,'
        ' "ipGenAddr": "10.255.0.1", "domain": "local", "rd": "10.255.0.1:1",'
        ' "nlriType": "imet"}, "evpnRoutePaths": [' + _imet_path("") + "]},"
        '"RD: 10.255.0.1:1 imet 10020 10.255.0.1": {"routeKeyDetail": {"eti": 10020,'
        ' "ipGenAddr": "10.255.0.1", "domain": "local", "rd": "10.255.0.1:1",'
        ' "nlriType": "imet"}, "evpnRoutePaths": [' + _imet_path("") + "]}}}"
    )
    routes = parse_show_bgp_evpn_json(text)
    assert [r.ethernet_tag for r in routes] == [10010, 10020]
    assert {r.network for r in routes} == {"10.255.0.1/32"}
    assert {r.route_distinguisher for r in routes} == {"10.255.0.1:1"}
    assert routes[0] != routes[1]


@pytest.mark.parametrize(
    "printed, expected",
    [
        ("65000.1:100", "4259840001:100"),
        ("4259840001:100", "4259840001:100"),
        ("10.9.0.2:100", "10.9.0.2:100"),
    ],
)
def test_parse_show_bgp_evpn_json_route_distinguisher(
    printed: str, expected: str
) -> None:
    """An RD with an asdot AS is read as asplain; one with an IP is unchanged."""
    text = (
        '{"vrf": "default", "evpnRoutes": {"RD: x ip-prefix 10.8.0.1/32":'
        ' {"routeKeyDetail": {"ipGenPrefix": "10.8.0.1/32",'
        f' "rd": "{printed}"}}, "evpnRoutePaths": [' + _imet_path("") + "]}}}"
    )
    assert [r.route_distinguisher for r in parse_show_bgp_evpn_json(text)] == [expected]
