from collections.abc import Sequence
from pathlib import Path

import pytest
from pybatfish.datamodel import NextHop, NextHopDiscard, NextHopIp

from lab_validation.parsers.frr.models.routes import FrrIpRoute
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import BgpRibRoute

from .FrrValidator import FrrValidator
from .vendor_validator import ValidationError

# Real output from a containerlab FRR 10.7.1 node, trimmed.
SHOW_INTERFACE_VRF_ALL = """\
Interface eth0 is up, line protocol is up
  Link ups:       0    last: (never)
  Link downs:     0    last: (never)
  vrf: default
  index 2 metric 0 mtu 1500 speed 10000 txqlen 0
  flags: <UP,LOWER_UP,BROADCAST,RUNNING,MULTICAST>
  Type: Ethernet
  inet 172.20.20.5/24
  Interface Type VETH
Interface eth1 is up, line protocol is up
  Link ups:       0    last: (never)
  Link downs:     0    last: (never)
  vrf: default
  index 33 metric 0 mtu 1500 speed 10000 txqlen 0
  flags: <UP,LOWER_UP,BROADCAST,RUNNING,MULTICAST>
  Type: Ethernet
  inet 10.0.1.0/31
  Interface Type VETH
"""

SHOW_IP_ROUTE_VRF_ALL_JSON = """\
{
"default":{
"10.0.1.0/31":[{"prefix":"10.0.1.0/31","protocol":"connected","selected":true,
  "distance":0,"metric":0,"vrfName":"default",
  "nexthops":[{"directlyConnected":true,"interfaceName":"eth1","active":true}]}],
"10.0.1.0/32":[{"prefix":"10.0.1.0/32","protocol":"local","selected":true,
  "distance":0,"metric":0,"vrfName":"default",
  "nexthops":[{"directlyConnected":true,"interfaceName":"eth1","active":true}]}],
"172.20.20.0/24":[{"prefix":"172.20.20.0/24","protocol":"connected","selected":true,
  "distance":0,"metric":0,"vrfName":"default",
  "nexthops":[{"directlyConnected":true,"interfaceName":"eth0","active":true}]}]
}
}
"""


def _validator(tmp_path: Path) -> FrrValidator:
    (tmp_path / FrrValidator.SHOW_INTERFACES_FILENAME_TXT).write_text(
        SHOW_INTERFACE_VRF_ALL
    )
    (tmp_path / FrrValidator.SHOW_ROUTE_FILENAME_TXT).write_text(
        SHOW_IP_ROUTE_VRF_ALL_JSON
    )
    return FrrValidator(tmp_path)


def _batfish_iface(name: str, mtu: int) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        active=True,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=int(10e9),
        description=None,
        mtu=mtu,
        speed=int(10e9),
        switchport=False,
        switchport_mode="NONE",
        vrf="default",
    )


def test_validate_interface_properties_skips_management_port(tmp_path: Path) -> None:
    batfish = [_batfish_iface("eth1", mtu=1500)]
    assert _validator(tmp_path).validate_interface_properties(batfish, set()) == {}


def test_validate_interface_properties_mismatch(tmp_path: Path) -> None:
    batfish = [_batfish_iface("eth1", mtu=9500)]
    assert _validator(tmp_path).validate_interface_properties(batfish, set()) == {
        "batfish_mismatch": {"eth1": {"mtu": "Batfish: 9500, show_data: 1500"}}
    }


def test_show_route_processed_drops_local_and_management_routes(
    tmp_path: Path,
) -> None:
    validator = _validator(tmp_path)
    assert validator._show_route_processed(validator._parse_routes()) == [
        FrrIpRoute(
            vrf="default",
            network="10.0.1.0/31",
            protocol="connected",
            next_hop_ip=None,
            admin_distance=0,
            next_hop_int="eth1",
            metric=0,
            active=True,
            blackhole=False,
        )
    ]


# Real output from a containerlab FRR 10.7.1 node, trimmed: a path the node
# originated, a best path learned over eBGP, and a valid path that lost.
SHOW_BGP_VRF_ALL_IPV4_UNICAST_JSON = """\
{
"default":{
 "vrfId": 0,
 "vrfName": "default",
 "routes": { "192.0.2.0/24": [{"valid":true,"bestpath":true,
   "pathFrom":"external","prefix":"192.0.2.0","prefixLen":24,"metric":0,
   "weight":32768,"peerId":"(unspec)","path":"","origin":"IGP",
   "nexthops":[{"ip":"0.0.0.0","afi":"ipv4","used":true}]}],
 "198.51.100.0/24": [{"valid":true,"bestpath":true,"pathFrom":"external",
   "prefix":"198.51.100.0","prefixLen":24,"weight":0,"peerId":"10.0.23.0",
   "path":"64500 64500","origin":"incomplete",
   "nexthops":[{"ip":"10.0.23.0","afi":"ipv4","used":true}]},
  {"valid":true,"pathFrom":"external","prefix":"198.51.100.0",
   "prefixLen":24,"weight":0,"peerId":"10.0.34.0","path":"64499 64601 64601",
   "origin":"IGP","nexthops":[{"ip":"10.0.34.0","afi":"ipv4","used":true}]}]
 } }
}
"""


def _bgp_validator(tmp_path: Path) -> FrrValidator:
    (tmp_path / FrrValidator.SHOW_BGP_FILENAME_TXT).write_text(
        SHOW_BGP_VRF_ALL_IPV4_UNICAST_JSON
    )
    return FrrValidator(tmp_path)


def _batfish_bgp_route(
    network: str, next_hop: NextHop, as_path: str, origin_type: str, weight: int
) -> BgpRibRoute:
    return BgpRibRoute(
        next_hop,
        vrf="default",
        network=network,
        protocol="bgp",
        as_path=as_path,
        metric=0,
        local_preference=100,
        communities=[],
        origin_protocol=None,
        origin_type=origin_type,
        weight=weight,
        tag=None,
    )


def _batfish_bgp_routes(learned_as_path: str) -> list[BgpRibRoute]:
    return [
        _batfish_bgp_route("192.0.2.0/24", NextHopDiscard(), "", "igp", 32768),
        _batfish_bgp_route(
            "198.51.100.0/24",
            NextHopIp("10.0.23.0"),
            learned_as_path,
            "incomplete",
            0,
        ),
    ]


def test_validate_bgp_rib_routes_match(tmp_path: Path) -> None:
    routes = _batfish_bgp_routes("64500 64500")
    assert _bgp_validator(tmp_path).validate_bgp_rib_routes(routes) == {}


def test_validate_bgp_rib_routes_as_path_mismatch(tmp_path: Path) -> None:
    routes = _batfish_bgp_routes("64500 64601")
    failures = _bgp_validator(tmp_path).validate_bgp_rib_routes(routes)
    assert len(failures) == 1
    assert "as_path" in next(iter(failures.values()))


def test_validate_bgp_rib_routes_missing_in_batfish(tmp_path: Path) -> None:
    routes = _batfish_bgp_routes("64500 64500")[:1]
    failures = _bgp_validator(tmp_path).validate_bgp_rib_routes(routes)
    assert [k.split(":")[0] for k in failures] == ["Device only"]


def test_validate_bgp_rib_routes_not_collected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="was not collected"):
        FrrValidator(tmp_path).validate_bgp_rib_routes([])


# The paths of SHOW_BGP_VRF_ALL_IPV4_UNICAST_JSON in the form of FRR 10.7.1's
# detail output, with communities added by hand.
SHOW_BGP_VRF_ALL_IPV4_UNICAST_DETAIL_JSON = """\
{
"default":{
 "vrfId": 0,
 "vrfName": "default",
 "routes": { "192.0.2.0/24": [{"aspath":{"string":"Local","segments":[],
   "length":0},"origin":"IGP","metric":0,"weight":32768,"valid":true,
   "sourced":true,"local":true,"bestpath":{"overall":true},
   "nexthops":[{"ip":"0.0.0.0","afi":"ipv4","used":true}],
   "peer":{"peerId":"0.0.0.0","routerId":"10.255.0.3"}}],
 "198.51.100.0/24": [{"aspath":{"string":"64500 64500"},"origin":"incomplete",
   "valid":true,"bestpath":{"overall":true},
   "community":{"string":"65000:100 no-export","list":["65000:100","no-export"]},
   "extendedCommunity":{"string":"RT:65000:1 RT:10.0.0.1:7 SoO:4200000000:2"},
   "largeCommunity":{"string":"65000:1:2","list":["65000:1:2"]},
   "nexthops":[{"ip":"10.0.23.0","afi":"ipv4","used":true}],
   "peer":{"peerId":"10.0.23.0","routerId":"10.255.0.2","type":"external"}},
  {"aspath":{"string":"64499 64601 64601"},"origin":"IGP","valid":true,
   "nexthops":[{"ip":"10.0.34.0","afi":"ipv4","used":true}],
   "peer":{"peerId":"10.0.34.0","routerId":"10.255.0.4","type":"external"}}]
 } }
}
"""

LEARNED_COMMUNITIES = [
    "65000:100",
    "65535:65281",
    "2:65000:1",
    "258:167772161L:7",
    "515:4200000000L:2",
    "large:65000:1:2",
]


def _bgp_detail_validator(tmp_path: Path) -> FrrValidator:
    (tmp_path / FrrValidator.SHOW_BGP_DETAIL_FILENAME_TXT).write_text(
        SHOW_BGP_VRF_ALL_IPV4_UNICAST_DETAIL_JSON
    )
    return _bgp_validator(tmp_path)


def _with_communities(
    routes: list[BgpRibRoute], communities: Sequence[str]
) -> list[BgpRibRoute]:
    learned = routes[1]
    return [
        routes[0],
        BgpRibRoute(
            learned.next_hop,
            vrf=learned.vrf,
            network=learned.network,
            protocol=learned.protocol,
            as_path=" ".join(map(str, learned.as_path)),
            metric=learned.metric,
            local_preference=learned.local_preference,
            # The attrs plugin cannot type a converter=tuple field.
            communities=communities,  # type: ignore[arg-type]
            origin_protocol=None,
            origin_type=learned.origin_type,
            weight=learned.weight,
            tag=None,
        ),
    ]


def test_validate_bgp_rib_routes_communities_match(tmp_path: Path) -> None:
    routes = _with_communities(_batfish_bgp_routes("64500 64500"), LEARNED_COMMUNITIES)
    assert _bgp_detail_validator(tmp_path).validate_bgp_rib_routes(routes) == {}


def test_validate_bgp_rib_routes_extended_community_missing(tmp_path: Path) -> None:
    """A path whose extended community Batfish lacks is a difference."""
    communities = [c for c in LEARNED_COMMUNITIES if c != "2:65000:1"]
    routes = _with_communities(_batfish_bgp_routes("64500 64500"), communities)
    failures = _bgp_detail_validator(tmp_path).validate_bgp_rib_routes(routes)
    assert len(failures) == 1
    assert "communities" in next(iter(failures.values()))


def test_validate_bgp_rib_routes_communities_not_collected(tmp_path: Path) -> None:
    """Without the detail form, communities are not compared."""
    routes = _batfish_bgp_routes("64500 64500")
    assert _bgp_validator(tmp_path).validate_bgp_rib_routes(routes) == {}
