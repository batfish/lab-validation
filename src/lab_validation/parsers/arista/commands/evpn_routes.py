import ipaddress
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..models.routes import AristaEvpnRoute
from .bgp_routes import get_as_path_and_origin, get_origin_protocol, parse_asn

ACTIVE = "active"
AS_PATH = "asPath"
AS_PATH_ENTRY = "asPathEntry"
AS_PATH_TYPE = "asPathType"
COMMUNITIES = "communities"
ETHERNET_TAG = "eti"
EXT_COMMUNITIES = "extCommunities"
EVPN_ROUTES = "evpnRoutes"
EVPN_ROUTE_PATHS = "evpnRoutePaths"
IP_GEN_ADDR = "ipGenAddr"
IP_GEN_PREFIX = "ipGenPrefix"
ORIGIN = "origin"
LOCAL_PREFERENCE = "localPreference"
MED = "med"
NEXT_HOP = "nextHop"
RD = "rd"
ROUTE_DETAIL = "routeDetail"
ROUTE_KEY_DETAIL = "routeKeyDetail"
ROUTE_TYPE = "routeType"
WEIGHT = "weight"
VRF = "vrf"

# An RD whose administrator is an AS in asdot. One with an IP address has more dots.
_ASDOT_RD = re.compile(r"(\d+\.\d+):(\d+)")

# The names EOS prints for well-known standard communities, and the numeric
# form in which Batfish writes them. EOS prints the others as numbers.
_WELL_KNOWN_COMMUNITIES = {
    "internet": "0:0",
    "GSHUT": "65535:0",
    "llgr-stale": "65535:6",
    "no-llgr": "65535:7",
    "no-export": "65535:65281",
    "no-advertise": "65535:65282",
    "local-as": "65535:65283",
}
_STANDARD_COMMUNITY = re.compile(r"\d+:\d+")

# EOS' prefix for a route target, and the type and subtype Batfish writes it
# with: a 2-byte AS, an IPv4 address, or a 4-byte AS.
_ROUTE_TARGET_TYPES = {
    "Route-Target-AS": 0x0002,
    "Route-Target-IP": 0x0102,
    "Route-Target-AS4": 0x0202,
}
# Extended communities that VXLAN adds to a route, which are not compared.
_IGNORED_EXTENDED_COMMUNITIES = ("TunnelEncap", "EvpnRouterMac")


def parse_show_bgp_evpn_json(
    text: str,
    communities: Mapping[str, frozenset[str] | None] | None = None,
) -> Sequence[AristaEvpnRoute]:
    """The paths in 'show bgp evpn | json'.

    communities, from parse_show_bgp_evpn_detail_json_communities, gives each
    active path its communities.
    """
    json_obj = json.loads(text)
    routes: list[AristaEvpnRoute] = []
    if EVPN_ROUTES not in json_obj:
        return routes
    assert VRF in json_obj
    routes += _get_evpn_routes(json_obj[VRF], json_obj[EVPN_ROUTES], communities)
    return routes


def parse_show_bgp_evpn_detail_json_communities(
    text: str,
) -> dict[str, frozenset[str] | None]:
    """The communities of the active path of each route in
    'show bgp evpn detail | json', as Batfish writes them.

    Keyed as evpnRoutes is, which identifies the route in 'show bgp evpn | json'
    too. Neither output prints a path's peer, so a route with more than one
    active path maps to None: its paths cannot be told apart.
    """
    result: dict[str, frozenset[str] | None] = {}
    for key, route in json.loads(text).get(EVPN_ROUTES, {}).items():
        for path in route[EVPN_ROUTE_PATHS]:
            if path[ROUTE_TYPE][ACTIVE]:
                result[key] = (
                    None if key in result else _path_communities(path[ROUTE_DETAIL])
                )
    return result


def _path_communities(route_detail: dict[str, Any]) -> frozenset[str]:
    communities = {_standard_community(c) for c in route_detail[COMMUNITIES]}
    communities |= {
        _route_target(c)
        for c in route_detail[EXT_COMMUNITIES]
        if c.partition(":")[0] not in _IGNORED_EXTENDED_COMMUNITIES
    }
    return frozenset(communities)


def _standard_community(c: str) -> str:
    if c in _WELL_KNOWN_COMMUNITIES:
        return _WELL_KNOWN_COMMUNITIES[c]
    if not _STANDARD_COMMUNITY.fullmatch(c):
        raise ValueError(f"Unrecognized community {c!r}")
    return c


def _route_target(c: str) -> str:
    """Convert EOS' ``Route-Target-<kind>:GA:LA`` to Batfish's form.

    Batfish writes ``(type << 8 | subtype):GA:LA``, with an IPv4 address as
    its 32-bit integer and an ``L`` after a global administrator that is not a
    2-byte AS. EOS prints a 4-byte AS in asdot when so configured.
    """
    kind, _, value = c.partition(":")
    if kind not in _ROUTE_TARGET_TYPES:
        raise ValueError(f"Unrecognized extended community {c!r}")
    ga, _, la = value.rpartition(":")
    if kind == "Route-Target-IP":
        ga = f"{int(ipaddress.IPv4Address(ga))}L"
    elif kind == "Route-Target-AS4":
        ga = f"{parse_asn(ga)}L"
    return f"{_ROUTE_TARGET_TYPES[kind]}:{ga}:{la}"


def _get_evpn_routes(
    vrf: str,
    json_obj: dict[Any, Any],
    communities: Mapping[str, frozenset[str] | None] | None,
) -> Sequence[AristaEvpnRoute]:
    routes: list[AristaEvpnRoute] = []
    for key, routes_obj in json_obj.items():
        assert ROUTE_KEY_DETAIL in routes_obj
        key_detail = routes_obj[ROUTE_KEY_DETAIL]
        assert IP_GEN_PREFIX in key_detail or IP_GEN_ADDR in key_detail
        assert RD in key_detail
        assert EVPN_ROUTE_PATHS in routes_obj

        network_prefix = (
            key_detail[IP_GEN_PREFIX]
            if IP_GEN_PREFIX in key_detail
            else key_detail[IP_GEN_ADDR]
        )
        rd = _get_route_distinguisher(key_detail[RD])
        # Optional: present on the route types whose NLRI has an Ethernet tag.
        ethernet_tag = key_detail.get(ETHERNET_TAG)

        for path in routes_obj[EVPN_ROUTE_PATHS]:
            assert AS_PATH_ENTRY in path
            assert AS_PATH in path[AS_PATH_ENTRY]
            assert AS_PATH_TYPE in path[AS_PATH_ENTRY]
            assert NEXT_HOP in path
            assert ROUTE_TYPE in path
            assert ACTIVE in path[ROUTE_TYPE]
            assert ORIGIN in path[ROUTE_TYPE]

            next_hop = path[NEXT_HOP] if path[NEXT_HOP] != "" else None
            routes.append(
                AristaEvpnRoute(
                    vrf=vrf,
                    network=network_prefix,
                    as_path=_get_as_path(path[AS_PATH_ENTRY][AS_PATH]),
                    as_path_type=path[AS_PATH_ENTRY][AS_PATH_TYPE],
                    local_preference=path.get(LOCAL_PREFERENCE, None),
                    med=path.get(MED),
                    weight=path.get(WEIGHT, None),
                    next_hop_ip=next_hop,
                    is_active=path[ROUTE_TYPE][ACTIVE],
                    origin=path[ROUTE_TYPE][ORIGIN],
                    origin_protocol=get_origin_protocol(
                        path[AS_PATH_ENTRY][AS_PATH_TYPE]
                    ),
                    route_distinguisher=rd,
                    ethernet_tag=None if ethernet_tag is None else int(ethernet_tag),
                    communities=(
                        communities[key]
                        if communities is not None and path[ROUTE_TYPE][ACTIVE]
                        else None
                    ),
                )
            )
    return routes


def _get_as_path(as_path: str) -> Sequence[int | tuple[int, ...]]:
    # routeType.origin has the origin code that ends the path.
    return get_as_path_and_origin(as_path)[0]


def _get_route_distinguisher(rd: str) -> str:
    match = _ASDOT_RD.fullmatch(rd)
    if match is None:
        return rd
    return f"{parse_asn(match[1])}:{match[2]}"
