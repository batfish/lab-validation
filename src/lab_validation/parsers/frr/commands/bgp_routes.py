import json
from collections.abc import Sequence
from typing import Any

from ...common.utils import normalized_network
from ..models.routes import FrrBgpRoute, FrrBgpRouteNextHop

AFI = "afi"
# Cumulus' FRR writes the AS path as "aspath" and the MED as "med"; FRR 10
# writes them as "path" and "metric".
ASPATH = "aspath"
ASPATH_FRR10 = "path"
BESTPATH = "bestpath"
IP = "ip"
LOCAL_PREF = "locPrf"
MED = "med"
MED_FRR10 = "metric"
MULTIPATH = "multipath"
NEXTHOPS = "nexthops"
ORIGIN = "origin"
PATH_FROM = "pathFrom"
PEER_ID = "peerId"
# The peerId of a path the node originated.
LOCAL_PEER_ID = "(unspec)"
ROUTES = "routes"
SCOPE = "scope"
USED = "used"
VALID = "valid"
WEIGHT = "weight"


# vtysh prints this instead of JSON when bgpd is not among the running daemons.
BGPD_NOT_RUNNING = "bgpd is not running"


def parse_show_ip_bgp_vrf_all_json(text: str) -> Sequence[FrrBgpRoute]:
    # vtysh prints nothing when bgpd has no BGP instance.
    if text.strip() in ("", BGPD_NOT_RUNNING):
        return []
    json_obj = json.loads(text)
    routes: list[FrrBgpRoute] = []
    for vrf_name in json_obj:
        if ROUTES in json_obj[vrf_name]:
            routes += _get_bgp_routes(vrf_name, json_obj[vrf_name][ROUTES])
    return routes


def _get_bgp_routes(vrf: str, json_obj: dict[Any, Any]) -> Sequence[FrrBgpRoute]:
    routes: list[FrrBgpRoute] = []
    for network in json_obj:
        routes_obj = json_obj[network]

        for path in routes_obj:
            assert (ASPATH in path) != (ASPATH_FRR10 in path)
            assert NEXTHOPS in path
            assert ORIGIN in path
            assert PATH_FROM in path
            assert PEER_ID in path
            assert WEIGHT in path
            assert VALID in path

            routes.append(
                FrrBgpRoute(
                    vrf=vrf,
                    network=network,
                    is_valid=path[VALID],
                    is_bestpath=path.get(BESTPATH, False),
                    is_multipath=path.get(MULTIPATH, False),
                    origin=path[ORIGIN],
                    path_from=path[PATH_FROM],
                    peer_id=path[PEER_ID],
                    as_path=_get_as_path(path.get(ASPATH, path.get(ASPATH_FRR10))),
                    med=path.get(MED, path.get(MED_FRR10)),
                    local_pref=path.get(LOCAL_PREF),
                    weight=path[WEIGHT],
                    next_hops=_get_next_hops(path[NEXTHOPS]),
                )
            )
    return routes


def _get_as_path(as_path: str) -> Sequence[int]:
    return tuple(map(int, as_path.split()))


def _get_next_hops(json_obj: list[dict[Any, Any]]) -> Sequence[FrrBgpRouteNextHop]:
    next_hops: list[FrrBgpRouteNextHop] = []
    for next_hop in json_obj:
        assert IP in next_hop
        assert AFI in next_hop

        next_hops.append(
            FrrBgpRouteNextHop(
                ip=next_hop[IP],
                afi=next_hop[AFI],
                scope=next_hop.get(SCOPE, None),
                is_used=next_hop.get(USED, False),
            )
        )

    return next_hops


# FRR's names for well-known standard communities, and the numeric form in
# which Batfish writes them.
_WELL_KNOWN_COMMUNITIES = {
    "internet": "0:0",
    "graceful-shutdown": "65535:0",
    "accept-own": "65535:1",
    "llgr-stale": "65535:6",
    "no-llgr": "65535:7",
    "accept-own-nexthop": "65535:8",
    "blackhole": "65535:666",
    "no-export": "65535:65281",
    "no-advertise": "65535:65282",
    "local-AS": "65535:65283",
    "no-peer": "65535:65284",
}

# FRR's prefix for an extended community's subtype, as Batfish encodes it.
_EXTENDED_COMMUNITY_SUBTYPES = {"RT": 0x02, "SoO": 0x03}


def _standard_community(c: str) -> str:
    if c in _WELL_KNOWN_COMMUNITIES:
        return _WELL_KNOWN_COMMUNITIES[c]
    high, sep, low = c.partition(":")
    if not (sep and high.isdigit() and low.isdigit()):
        raise ValueError(
            f"Unrecognized community {c!r}; add it to _WELL_KNOWN_COMMUNITIES in "
            "parsers/frr/commands/bgp_routes.py"
        )
    return c


def _extended_community(c: str) -> str:
    """Convert FRR's ``RT:GA:LA`` or ``SoO:GA:LA`` to Batfish's form.

    Batfish writes ``(type << 8 | subtype):GA:LA``, with an ``L`` after a
    global administrator that is not a 2-byte AS: type 0x00 for a 2-byte AS
    (``RT:65000:1`` -> ``2:65000:1``), 0x01 for an IPv4 address, written as
    its 32-bit integer (``RT:1.2.3.4:100`` -> ``258:16909060L:100``), and 0x02
    for a 4-byte AS (``RT:4200000000:1`` -> ``514:4200000000L:1``).
    """
    parts = c.split(":")
    if len(parts) != 3 or parts[0] not in _EXTENDED_COMMUNITY_SUBTYPES:
        raise ValueError(
            f"Unrecognized extended community {c!r}; extend _extended_community "
            "in parsers/frr/commands/bgp_routes.py"
        )
    kind, ga, la = parts
    subtype = _EXTENDED_COMMUNITY_SUBTYPES[kind]
    if "." in ga:
        octets = [int(o) for o in ga.split(".")]
        if len(octets) != 4 or any(o > 0xFF for o in octets):
            raise ValueError(f"Unrecognized global administrator in {c!r}")
        address = int.from_bytes(bytes(octets), "big")
        return f"{0x0100 | subtype}:{address}L:{la}"
    if int(ga) > 0xFFFF:
        return f"{0x0200 | subtype}:{ga}L:{la}"
    return f"{subtype}:{ga}:{la}"


def _community_strings(attribute: dict[str, Any] | None) -> list[str]:
    if not attribute:
        return []
    # FRR gives standard and large communities a list; extended ones only
    # the string, space-separated.
    if "list" in attribute:
        return [str(c) for c in attribute["list"]]
    return str(attribute["string"]).split()


def _path_communities(path: dict[str, Any]) -> frozenset[str]:
    """The communities of one path in 'show bgp ... detail json', as Batfish
    writes them."""
    communities = {
        _standard_community(c) for c in _community_strings(path.get("community"))
    }
    communities |= {
        _extended_community(c)
        for c in _community_strings(path.get("extendedCommunity"))
    }
    communities |= {
        f"large:{c}" for c in _community_strings(path.get("largeCommunity"))
    }
    return frozenset(communities)


def parse_show_bgp_vrf_all_ipv4_unicast_detail_communities(
    text: str,
) -> dict[tuple[str, str, str], frozenset[str] | None]:
    """The communities of each path in 'show bgp vrf all ipv4 unicast detail json'.

    Keyed by VRF, network and the peer the path is from, which identify a
    path in 'show bgp vrf all ipv4 unicast json' too. A key that more than one
    path has (add-path) maps to None: its paths cannot be told apart there.
    """
    if text.strip() in ("", BGPD_NOT_RUNNING):
        return {}
    json_obj = json.loads(text)
    result: dict[tuple[str, str, str], frozenset[str] | None] = {}
    for vrf_name, vrf in json_obj.items():
        for network, paths in vrf.get(ROUTES, {}).items():
            for path in paths:
                peer_id = path["peer"][PEER_ID]
                # The detail form gives a path the node originated peer
                # 0.0.0.0; the other form gives it "(unspec)".
                if peer_id == "0.0.0.0":
                    peer_id = LOCAL_PEER_ID
                key = (vrf_name, normalized_network(network), str(peer_id))
                result[key] = None if key in result else _path_communities(path)
    return result
