import json
from collections.abc import Mapping, Sequence
from typing import Any

from ..models.routes import AristaBgpRoute, normalized_network
from .asn import parse_asn
from .communities import path_communities

ACTIVE = "active"
ADDRESS = "address"
AS_PATH = "asPath"
AS_PATH_ENTRY = "asPathEntry"
AS_PATH_TYPE = "asPathType"
BGP_ROUTE_ENTRIES = "bgpRouteEntries"
BGP_ROUTE_PATHS = "bgpRoutePaths"
COMMUNITY_LIST = "communityList"
ECMP = "ecmp"
ECMP_HEAD = "ecmpHead"
EXT_COMMUNITY_LIST = "extCommunityList"
LARGE_COMMUNITY_LIST = "largeCommunityList"
LOCAL_AGG = "localAgg"
LOCAL_PREFERENCE = "localPreference"
MED = "med"
NEXT_HOP = "nextHop"
NOT_INSTALLED_REASON = "notInstalledReason"
ORIGIN = "origin"
PEER_ADDR = "peerAddr"
PEER_ENTRY = "peerEntry"
ROUTE_DETAIL = "routeDetail"
ROUTE_TYPE = "routeType"
VRFS = "vrfs"
WEIGHT = "weight"


# A path's VRF, prefix, and peer. The peer is "" on a path the node originated.
PathKey = tuple[str, str, str]


def parse_show_ip_bgp_vrf_all_json(
    text: str,
    communities: Mapping[PathKey, frozenset[str] | None] | None = None,
) -> Sequence[AristaBgpRoute]:
    """The paths in 'show ip bgp vrf all | json'.

    communities, from parse_show_bgp_ipv4_unicast_detail_vrf_all_json_communities,
    gives each path its communities.
    """
    json_obj = json.loads(text)
    routes: list[AristaBgpRoute] = []
    if VRFS not in json_obj:
        return routes
    for vrf_name in json_obj[VRFS]:
        if BGP_ROUTE_ENTRIES in json_obj[VRFS][vrf_name]:
            routes += _get_bgp_routes(
                vrf_name, json_obj[VRFS][vrf_name][BGP_ROUTE_ENTRIES], communities
            )
    return routes


def parse_show_bgp_ipv4_unicast_detail_vrf_all_json_communities(
    text: str,
) -> dict[PathKey, frozenset[str] | None]:
    """The communities of each path in
    'show bgp ipv4 unicast detail vrf all | json', as Batfish writes them.

    Keyed by VRF, prefix, and peer, which 'show ip bgp vrf all | json' prints
    too. Several paths can have one key, e.g. routes imported from EVPN with
    different RDs. They cannot be told apart there, so the key maps to None
    unless they all have the same communities.
    """
    result: dict[PathKey, frozenset[str] | None] = {}
    for vrf_name, vrf in json.loads(text).get(VRFS, {}).items():
        for network, entry in vrf.get(BGP_ROUTE_ENTRIES, {}).items():
            for path in entry[BGP_ROUTE_PATHS]:
                key = (
                    vrf_name,
                    normalized_network(network),
                    path[PEER_ENTRY][PEER_ADDR],
                )
                detail = path[ROUTE_DETAIL]
                communities = path_communities(
                    detail[COMMUNITY_LIST], detail[EXT_COMMUNITY_LIST]
                ) | {f"large:{c}" for c in detail[LARGE_COMMUNITY_LIST]}
                if result.setdefault(key, communities) != communities:
                    result[key] = None
    return result


def _get_bgp_routes(
    vrf: str,
    json_obj: dict[Any, Any],
    communities: Mapping[PathKey, frozenset[str] | None] | None,
) -> Sequence[AristaBgpRoute]:
    routes: list[AristaBgpRoute] = []
    for network in json_obj:
        routes_obj = json_obj[network]
        assert BGP_ROUTE_PATHS in routes_obj
        assert ADDRESS in routes_obj

        for path in routes_obj[BGP_ROUTE_PATHS]:
            assert AS_PATH_ENTRY in path
            assert AS_PATH in path[AS_PATH_ENTRY]
            assert ROUTE_TYPE in path
            assert ACTIVE in path[ROUTE_TYPE]
            next_hop_ip = path.get(NEXT_HOP)
            if next_hop_ip == "":
                next_hop_ip = None

            as_path, origin_type = get_as_path_and_origin(path[AS_PATH_ENTRY][AS_PATH])
            routes.append(
                AristaBgpRoute(
                    vrf=vrf,
                    network=network,
                    next_hop_ip=next_hop_ip,
                    local_preference=path.get(LOCAL_PREFERENCE, None),
                    metric=path.get(MED, None),
                    as_path=as_path,
                    weight=get_weight(path.get(WEIGHT), next_hop_ip),
                    is_active=path[ROUTE_TYPE][ACTIVE],
                    is_ecmp=path[ROUTE_TYPE][ECMP],
                    is_ecmp_head=path[ROUTE_TYPE][ECMP_HEAD],
                    not_installed_reason=path[ROUTE_TYPE].get(
                        NOT_INSTALLED_REASON, None
                    ),
                    origin_protocol=_get_path_origin_protocol(path),
                    origin_type=origin_type,
                    communities=(
                        None
                        if communities is None
                        else communities[
                            (
                                vrf,
                                normalized_network(network),
                                path[PEER_ENTRY][PEER_ADDR],
                            )
                        ]
                    ),
                )
            )
    return routes


def get_weight(weight: int | None, next_hop_ip: str | None) -> int | None:
    if next_hop_ip is None and weight is None:
        # ribd(single-agent) EOS does not provide weight for local routes
        return 0
    else:
        return weight


def _get_path_origin_protocol(path: dict[str, Any]) -> str | None:
    # EOS marks the path an aggregate-address generates with localAgg and gives
    # it asPathType Local, or null on older releases. The key is otherwise absent.
    if path[ROUTE_TYPE].get(LOCAL_AGG, False):
        return "aggregate"
    return get_origin_protocol(path[AS_PATH_ENTRY].get(AS_PATH_TYPE))


_ORIGIN_TYPE_MAP = {"i": "igp", "e": "egp", "?": "incomplete"}

_ORIGIN_PROTOCOL_MAP = {
    "Internal": "ibgp",
    "External": "bgp",
    "Local": "bgp",
    # Batfish models routes from a peer in another confederation sub-AS as eBGP.
    "Confed-External": "bgp",
}


def get_as_path_and_origin(
    as_path: str,
) -> tuple[Sequence[int | tuple[int, ...]], str]:
    """Split an EOS AS path such as "(65001 65002) 7 i" into AS path and origin.

    Confederation segments are printed in parentheses. Each AS inside them
    becomes its own one-element tuple, matching how Batfish renders one
    confederation AS set per hop.
    """
    parts = as_path.split()
    origin_char = parts[-1]
    origin_type = _ORIGIN_TYPE_MAP[origin_char]
    as_numbers: list[int | tuple[int, ...]] = []
    in_confed = False
    for part in parts[:-1]:
        if part.startswith("("):
            assert not in_confed, as_path
            in_confed = True
            part = part[1:]
        closes = part.endswith(")")
        if closes:
            assert in_confed, as_path
            part = part[:-1]
        if part:
            asn = parse_asn(part)
            as_numbers.append((asn,) if in_confed else asn)
        if closes:
            in_confed = False
    assert not in_confed, as_path
    return tuple(as_numbers), origin_type


def get_origin_protocol(as_path_type: str | None) -> str | None:
    if as_path_type is None:
        return None
    return _ORIGIN_PROTOCOL_MAP[as_path_type]
