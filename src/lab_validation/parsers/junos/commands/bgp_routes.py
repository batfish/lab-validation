import json
from collections.abc import Sequence
from typing import Any

from ...common.utils import normalized_network
from ..commands.routes import _parse_evpn_type5_destination
from ..commands.utils import _parse_table_header, remove_unused_lines
from ..models.routes import JunosBgpRoute

# keys in the json object
LOCAL_PREFERENCE = "local-preference"
ACTIVE_TAG = "active-tag"
DATA = "data"
BGP = "BGP"
MED = "med"
METRIC = "metric"
NH = "nh"
NH_LOCAL_INTERFACE = "nh-local-interface"
PREFERENCE = "preference"
PROTOCOL_NAME = "protocol-name"
RT_ENTRY = "rt-entry"
RT_DESTINATION = "rt-destination"
RT = "rt"
ROUTE_TABLE = "route-table"
ROUTE_INFORMATION = "route-information"
TABLE_NAME = "table-name"
TO = "to"
VIA = "via"
AS_PATH = "as-path"
COMMUNITIES = "communities"
COMMUNITY = "community"
EXTENDED_COMMUNITY = "extended-community"
RT_PREFIX_LENGTH = "rt-prefix-length"
PEER_AS = "peer-as"
LOCAL_AS = "local-as"
TAG = "rt-tag"
BGP_RT_FLAG = "bgp-rt-flag"
GATEWAY = "gateway"


def _merge_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object, concatenating the values of repeated list keys.

    Junos's ``| display json`` repeats a key when its XML has elements of one
    name that are not adjacent. A route with standard, extended and large
    communities is printed with two ``"community"`` keys, the standard ones
    before ``"extended-community"`` and the large ones after it; ``json.loads``
    alone keeps only the last, and so drops the standard communities.
    """
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj and isinstance(obj[key], list) and isinstance(value, list):
            obj[key] = obj[key] + value
        else:
            obj[key] = value
    return obj


def parse_show_route_protocol_bgp_display_json(text: str) -> Sequence[JunosBgpRoute]:
    json_obj = json.loads(
        remove_unused_lines(text), object_pairs_hook=_merge_duplicate_keys
    )
    assert ROUTE_INFORMATION in json_obj
    bgp_routes: list[JunosBgpRoute] = []
    for rib in json_obj[ROUTE_INFORMATION]:
        assert ROUTE_TABLE in rib
        for table in rib[ROUTE_TABLE]:
            assert TABLE_NAME in table
            assert len(table[TABLE_NAME]) == 1
            vrf, rib = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib not in ("inet.0",):
                continue
            bgp_routes += _get_routes(vrf, table.get(RT, []))

    return bgp_routes


def parse_show_route_protocol_bgp_evpn_communities(
    text: str,
) -> dict[tuple[str, str], tuple[str, ...]]:
    """The communities of the active EVPN type 5 routes in bgp.evpn.0.

    Keyed by (route distinguisher, network). Takes the detail form, the only
    one with communities.
    """
    json_obj = json.loads(
        remove_unused_lines(text), object_pairs_hook=_merge_duplicate_keys
    )
    communities: dict[tuple[str, str], tuple[str, ...]] = {}
    for rib in json_obj[ROUTE_INFORMATION]:
        for table in rib[ROUTE_TABLE]:
            if table[TABLE_NAME][0][DATA] != "bgp.evpn.0":
                continue
            for route in table.get(RT, []):
                parsed = _parse_evpn_type5_destination(route[RT_DESTINATION][0][DATA])
                if parsed is None:
                    continue
                rd, network = parsed
                for entry in route[RT_ENTRY]:
                    if convert_active(entry[ACTIVE_TAG][0].get(DATA)):
                        communities[(rd, normalized_network(network))] = tuple(
                            _get_communities(entry)
                        )
    return communities


def _get_communities(entry: dict[str, Any]) -> list[Any]:
    # Standard and large communities live under "community" (repeated key; see
    # _merge_duplicate_keys); extended communities (route targets,
    # site-of-origin, generic type:ga:la literals) live under
    # "extended-community". Collect both so community comparison sees the full
    # set rather than silently dropping extended ones.
    comms = entry.get(COMMUNITIES, [{}])[0]
    return [
        c[DATA]
        for c in comms.get(COMMUNITY, []) + comms.get(EXTENDED_COMMUNITY, [])
        if c.get(DATA)
    ]


def _get_routes(vrf: str, route_json_obj: list[Any]) -> list[JunosBgpRoute]:
    bgp_routes: list[JunosBgpRoute] = []
    for route in route_json_obj:
        assert RT_DESTINATION in route
        assert len(route[RT_DESTINATION]) == 1
        # Brief form puts the full prefix in rt-destination (e.g. "10.10.0.0/24");
        # detail form splits it into rt-destination ("10.10.0.0") and rt-prefix-length ("24").
        network = route[RT_DESTINATION][0][DATA]
        if "/" not in network and RT_PREFIX_LENGTH in route:
            network = f"{network}/{route[RT_PREFIX_LENGTH][0][DATA]}"
        contributor_gateways = {
            gateway
            for entry in route[RT_ENTRY]
            if "MultipathContrib" in _get_bgp_flags(entry)
            for gateway in _get_gateways(entry)
        }
        for entry in route[RT_ENTRY]:
            assert ACTIVE_TAG in entry
            assert PROTOCOL_NAME in entry and len(entry[PROTOCOL_NAME]) == 1
            assert entry[PROTOCOL_NAME][0][DATA] == "BGP"
            assert PREFERENCE in entry and len(entry[PREFERENCE]) == 1
            assert AS_PATH in entry and len(entry[AS_PATH]) == 1
            assert LOCAL_PREFERENCE in entry and len(entry[LOCAL_PREFERENCE]) == 1

            active_tag = convert_active(entry[ACTIVE_TAG][0].get(DATA, None))
            protocol = entry[PROTOCOL_NAME][0][DATA]
            preference = entry[PREFERENCE][0][DATA]
            # Brief form puts MED in "med"; detail form puts it in "metric".
            if MED in entry:
                metric = entry[MED][0][DATA]
            elif METRIC in entry:
                metric = entry[METRIC][0][DATA]
            else:
                metric = None
            as_path_str = entry[AS_PATH][0][DATA]
            local_pref = entry[LOCAL_PREFERENCE][0][DATA]
            tag = entry.get(TAG, [{}])[0].get(DATA)
            communities = tuple(_get_communities(entry))

            # Only the detail form has peer-as and local-as.
            is_ibgp: bool | None = None
            if PEER_AS in entry and LOCAL_AS in entry:
                is_ibgp = entry[PEER_AS][0][DATA] == entry[LOCAL_AS][0][DATA]

            if NH not in entry:
                # Routes with next-hop reject/discard use "nhh" with
                # nh-type Discard/Reject instead of "nh" with to/via.
                assert "nhh" in entry
                nhh = entry["nhh"][0]
                nh_type = nhh["nh-type"][0][DATA]
                as_path, origin_type = _get_as_path(as_path_str)
                bgp_routes.append(
                    JunosBgpRoute(
                        network=network,
                        vrf=vrf,
                        is_active=active_tag,
                        preference=preference,
                        origin_protocol=protocol,
                        next_hop_ip=nh_type.lower(),
                        next_hop_int=nh_type.lower(),
                        metric=metric,
                        local_preference=local_pref,
                        as_path=as_path,
                        origin_type=origin_type,
                        communities=communities,
                        is_ibgp=is_ibgp,
                        aggregator=_get_aggregator(as_path_str),
                        tag=tag,
                    )
                )
                continue

            # A "Multipath" entry also lists the next hops of the entries that
            # contribute to it, which have rows of their own under their own
            # attributes. A recursive contributor's gateway is its protocol
            # next hop, which matches none of the resolved next hops listed.
            borrowed: set[str] = set()
            if "Multipath" in _get_bgp_flags(entry):
                borrowed = contributor_gateways - _get_gateways(entry)

            for nh in entry[NH]:
                assert TO not in nh or len(nh[TO]) == 1
                assert VIA in nh and len(nh[VIA]) == 1
                next_hop_int = nh[VIA][0][DATA]
                next_hop_ip = nh[TO][0][DATA]
                if next_hop_ip in borrowed:
                    continue
                as_path, origin_type = _get_as_path(as_path_str)

                bgp_routes.append(
                    JunosBgpRoute(
                        network=network,
                        vrf=vrf,
                        is_active=active_tag,
                        preference=preference,
                        origin_protocol=protocol,
                        next_hop_ip=next_hop_ip,
                        next_hop_int=next_hop_int,
                        metric=metric,
                        local_preference=local_pref,
                        as_path=as_path,
                        origin_type=origin_type,
                        communities=communities,
                        is_ibgp=is_ibgp,
                        aggregator=_get_aggregator(as_path_str),
                        tag=tag,
                    )
                )
    return bgp_routes


def _get_bgp_flags(entry: dict[str, Any]) -> list[str]:
    """The words of "bgp-rt-flag", which only the detail form has."""
    flags: str = entry.get(BGP_RT_FLAG, [{}])[0].get(DATA, "")
    return flags.split()


def _get_gateways(entry: dict[str, Any]) -> set[str]:
    return {gateway[DATA] for gateway in entry.get(GATEWAY, [])}


def _get_as_path(as_path_str: str) -> tuple[Sequence[int | tuple[int, ...]], str]:
    """Extract the AS Path from a string containing both AS Path and origin type.

    Confederation segments are printed in parentheses, "(65001 65002) 7 I". Each
    AS inside the parentheses becomes its own one-element tuple, matching how
    Batfish renders one confederation AS set per hop.
    """
    # `show route protocol bgp detail | display json` prefixes the value with
    # "AS path: " (e.g., "AS path: 65001 I"); strip it so we only parse the
    # numeric path plus origin tag.
    # Aggregate routes append the AGGREGATOR attribute on a second line
    # (e.g., "AS path: 65001 I\nAggregator: 65001 1.1.1.1"); drop it.
    # Reflected routes flag the path "(Originator)" and append "Cluster
    # list:" and "Originator ID:" lines; drop those too.
    as_path_str, *extra_lines = as_path_str.split("\n")
    assert all(
        line.startswith(("Aggregator:", "Cluster list:", "Originator ID:"))
        for line in extra_lines
    )
    if as_path_str.startswith("AS path:"):
        as_path_str = as_path_str[len("AS path:") :].strip()
    as_path_str = as_path_str.removesuffix("(Originator)")
    split = as_path_str.split()
    as_path_list, origin_type = split[:-1], split[-1]
    assert origin_type in {"I", "E", "?"}
    as_path: list[int | tuple[int, ...]] = []
    in_confed = False
    for part in as_path_list:
        if part.startswith("("):
            assert not in_confed, as_path_str
            in_confed = True
            part = part[1:]
        closes = part.endswith(")")
        if closes:
            assert in_confed, as_path_str
            part = part[:-1]
        if part:
            as_path.append((int(part),) if in_confed else int(part))
        if closes:
            in_confed = False
    assert not in_confed, as_path_str
    return (tuple(as_path), origin_type)


def _get_aggregator(as_path_str: str) -> tuple[int, str] | None:
    """Extract the AGGREGATOR attribute that follows the AS path, if any.

    Junos prints it on its own line after the AS path, e.g.
    "AS path: 65001 I\nAggregator: 65001 1.1.1.1".
    """
    for line in as_path_str.split("\n")[1:]:
        if line.startswith("Aggregator:"):
            asn, router_id = line[len("Aggregator:") :].split()
            return (int(asn), router_id)
    return None


def convert_active(active_tag: str | None) -> bool:
    if active_tag in ("*", "@", "#"):
        return True
    elif active_tag is None:
        return False
    else:
        raise Exception(f"'{active_tag}' is not expected active tag")
