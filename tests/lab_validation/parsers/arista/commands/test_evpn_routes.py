import json
from typing import Any

import pytest

from lab_validation.parsers.arista.commands.communities import (
    _extended_community,
    _standard_community,
)
from lab_validation.parsers.arista.commands.evpn_routes import (
    _get_as_path,
    parse_show_bgp_evpn_detail_json_communities,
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
                    "med": 50,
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
            med=50,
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


def _detail_path(
    active: bool, communities: list[str], ext_communities: list[str]
) -> dict[str, Any]:
    return {
        "routeType": {"active": active},
        "routeDetail": {
            "communities": communities,
            "extCommunities": ext_communities,
            "largeCommunities": ["65000:1:2"],
        },
    }


def test_parse_show_bgp_evpn_detail_json_communities() -> None:
    """Communities of the active path, as cEOS 4.37.1F prints them. A route
    with two active paths cannot be told apart, and one with none is absent."""
    vxlan = ["TunnelEncap:tunnelTypeVxlan", "EvpnRouterMac:00:1c:73:07:34:58"]
    routes = {
        "one": [
            _detail_path(False, ["100:9"], []),
            _detail_path(
                True,
                ["internet", "100:1", "no-export"],
                ["Route-Target-AS:20:20", *vxlan],
            ),
        ],
        "two": [_detail_path(True, [], []), _detail_path(True, [], [])],
        "none": [_detail_path(False, [], [])],
    }
    text = json.dumps(
        {"evpnRoutes": {k: {"evpnRoutePaths": v} for k, v in routes.items()}}
    )
    assert parse_show_bgp_evpn_detail_json_communities(text) == {
        "one": frozenset({"0:0", "100:1", "65535:65281", "2:20:20"}),
        "two": None,
    }
    assert (
        parse_show_bgp_evpn_detail_json_communities('{"errors": ["Not supported"]}')
        == {}
    )


def test_parse_show_bgp_evpn_json_communities() -> None:
    """Communities are given to the active path only."""
    paths = [
        _imet_path("10.0.0.1"),
        _imet_path("10.0.0.2").replace('"active": true', '"active": false'),
    ]
    text = (
        '{"vrf": "default", "evpnRoutes": {"key": {"routeKeyDetail":'
        ' {"ipGenAddr": "10.0.0.1", "rd": "10.0.0.1:1"},'
        ' "evpnRoutePaths": [' + ",".join(paths) + "]}}}"
    )
    routes = parse_show_bgp_evpn_json(text, {"key": frozenset({"2:1:1"})})
    assert [r.communities for r in routes] == [frozenset({"2:1:1"}), None]
    assert [r.communities for r in parse_show_bgp_evpn_json(text)] == [None, None]
    with pytest.raises(KeyError):
        parse_show_bgp_evpn_json(text, {})


@pytest.mark.parametrize(
    "printed, expected",
    [
        ("GSHUT", "65535:0"),
        ("llgr-stale", "65535:6"),
        ("no-llgr", "65535:7"),
        ("no-advertise", "65535:65282"),
        ("local-as", "65535:65283"),
        ("65535:65284", "65535:65284"),
    ],
)
def test_standard_community(printed: str, expected: str) -> None:
    assert _standard_community(printed) == expected


@pytest.mark.parametrize(
    "printed, expected",
    [
        ("Route-Target-AS:100:4294967295", "2:100:4294967295"),
        ("Route-Target-IP:10.255.0.1:9", "258:184483841L:9"),
        ("Route-Target-AS4:4200000000:7", "514:4200000000L:7"),
        ("Route-Target-AS4:64086.59904:7", "514:4200000000L:7"),
        ("Route-Origin-AS:65000:2", "3:65000:2"),
        ("Route-Origin-IP:10.255.0.1:9", "259:184483841L:9"),
        ("Route-Origin-AS4:4200000000:7", "515:4200000000L:7"),
    ],
)
def test_extended_community(printed: str, expected: str) -> None:
    assert _extended_community(printed) == expected


@pytest.mark.parametrize("community", ["EvpnMacMobility:sticky"])
def test_extended_community_unrecognized(community: str) -> None:
    with pytest.raises(ValueError, match="Unrecognized extended community"):
        _extended_community(community)


def test_standard_community_unrecognized() -> None:
    with pytest.raises(ValueError, match="Unrecognized community"):
        _standard_community("new-name")
