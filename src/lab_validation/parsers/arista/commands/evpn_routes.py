import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..models.routes import AristaEvpnRoute
from .asn import parse_asn
from .bgp_routes import get_as_path_and_origin, get_origin_protocol
from .communities import path_communities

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
                    None
                    if key in result
                    else path_communities(
                        path[ROUTE_DETAIL][COMMUNITIES],
                        path[ROUTE_DETAIL][EXT_COMMUNITIES],
                    )
                )
    return result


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
