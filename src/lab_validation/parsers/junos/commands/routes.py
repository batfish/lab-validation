import json
from collections.abc import Sequence
from typing import Any

from ..models.routes import (
    JunosEvpnEthernetSegmentRoute,
    JunosEvpnInclusiveMulticastRoute,
    JunosEvpnRoute,
    JunosMainRibRoute,
)
from .utils import _parse_table_header, remove_unused_lines

# keys in the json object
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
TAG = "rt-tag"
TO = "to"
VIA = "via"


def parse_show_route_display_json(text: str) -> Sequence[JunosMainRibRoute]:
    json_obj = json.loads(remove_unused_lines(text))
    assert ROUTE_INFORMATION in json_obj
    junos_routes: list[JunosMainRibRoute] = []
    for rib in json_obj[ROUTE_INFORMATION]:
        assert ROUTE_TABLE in rib
        for table in rib[ROUTE_TABLE]:
            assert TABLE_NAME in table
            assert len(table[TABLE_NAME]) == 1
            vrf, rib = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib not in ("inet.0",):
                continue
            junos_routes += _get_routes(vrf, table[RT])

    return junos_routes


def _get_routes(vrf: str, route_json_obj: list[Any]) -> list[JunosMainRibRoute]:
    junos_routes: list[JunosMainRibRoute] = []
    for route in route_json_obj:
        assert RT_DESTINATION in route
        assert len(route[RT_DESTINATION]) == 1
        network = route[RT_DESTINATION][0][DATA]
        for entry in route[RT_ENTRY]:
            assert ACTIVE_TAG in entry
            assert PROTOCOL_NAME in entry
            assert len(entry[PROTOCOL_NAME]) == 1
            assert PREFERENCE in entry
            assert len(entry[PREFERENCE]) == 1
            active = convert_active(entry[ACTIVE_TAG][0].get(DATA, None))
            protocol = entry[PROTOCOL_NAME][0][DATA]
            admin = entry[PREFERENCE][0][DATA]
            metric = (
                entry.get(MED, [{}])[0].get(DATA, None)
                if protocol == BGP
                else entry.get(METRIC, [{}])[0].get(DATA, None)
            )
            tag = entry.get(TAG, [{}])[0].get(DATA, None)

            nh_type = None
            if NH in entry:
                for nh in entry[NH]:
                    assert TO not in nh or len(nh[TO]) == 1
                    nh_int_key = NH_LOCAL_INTERFACE if protocol == "Local" else VIA
                    assert nh_int_key in nh and len(nh.get(nh_int_key)) == 1
                    next_hop_int = nh.get(nh_int_key)[0][DATA]
                    next_hop_ip = nh.get(TO, [{}])[0].get(DATA, None)

                    junos_routes.append(
                        JunosMainRibRoute(
                            network=network,
                            vrf=vrf,
                            protocol=protocol,
                            admin=admin,
                            next_hop_ip=next_hop_ip,
                            next_hop_int=next_hop_int,
                            metric=metric,
                            nh_type=nh_type,
                            active=active,
                            tag=tag,
                        )
                    )
            else:
                # Handling static null & aggregate routes
                #   Discard - represents static null route
                #   Reject - represents aggregate route

                assert "nh-type" in entry
                nh_type = entry["nh-type"][0]["data"]

                junos_routes.append(
                    JunosMainRibRoute(
                        network=network,
                        vrf=vrf,
                        protocol=protocol,
                        admin=admin,
                        next_hop_ip=None,
                        next_hop_int=None,
                        metric=metric,
                        nh_type=nh_type,
                        active=active,
                        tag=tag,
                    )
                )

    return junos_routes


def parse_show_route_evpn_display_json(text: str) -> Sequence[JunosEvpnRoute]:
    """Parse EVPN routes from show route | display json output.

    Only parses from bgp.evpn.0 table (the global EVPN RIB) to avoid
    double-counting routes that appear in per-VRF evpn.0 tables.
    """
    json_obj = json.loads(remove_unused_lines(text))
    assert ROUTE_INFORMATION in json_obj
    evpn_routes: list[JunosEvpnRoute] = []
    for rib in json_obj[ROUTE_INFORMATION]:
        assert ROUTE_TABLE in rib
        for table in rib[ROUTE_TABLE]:
            assert TABLE_NAME in table
            assert len(table[TABLE_NAME]) == 1
            vrf, rib_name = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib_name != "bgp.evpn.0":
                continue
            evpn_routes += _get_evpn_routes(table.get(RT, []))
    return evpn_routes


def parse_show_route_evpn_extensive_originated_as_paths(
    text: str,
) -> dict[tuple[str, str], tuple[tuple[int, ...], str]]:
    """AS path and origin of each EVPN type 5 route the device originates.

    Reads `show route table bgp.evpn.0 extensive | display json`. The
    brief `show route | display json` prints no AS path for a route the
    device originates; the extensive form prints the path the device holds
    (e.g. `AS path: 65200 I` for a route it learned over eBGP in a VRF),
    apart from the path it advertises, which is only in the free-text
    `tsi` field.

    Returns {(RD, network): (AS path, origin)} for active entries of
    protocol EVPN in bgp.evpn.0, and no routes on a device without that
    table.
    """
    # vSRX 21.3 reports the missing table in JSON that does not parse.
    if '"xnm:error"' in text and "No routing tables matching specification." in text:
        return {}
    json_obj = json.loads(remove_unused_lines(text))
    result: dict[tuple[str, str], tuple[tuple[int, ...], str]] = {}
    for rib in json_obj.get(ROUTE_INFORMATION, []):
        for table in rib.get(ROUTE_TABLE, []):
            _, rib_name = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib_name != "bgp.evpn.0":
                continue
            for route in table.get(RT, []):
                parsed = _parse_evpn_type5_destination(route[RT_DESTINATION][0][DATA])
                if parsed is None:
                    continue
                for entry in route.get(RT_ENTRY, []):
                    if not convert_active(entry.get(ACTIVE_TAG, [{}])[0].get(DATA)):
                        continue
                    if entry[PROTOCOL_NAME][0][DATA] != "EVPN":
                        continue
                    if "as-path" not in entry:
                        continue
                    as_path_str = entry["as-path"][0][DATA].strip()
                    as_path_str = as_path_str.removeprefix("AS path:")
                    result[parsed] = _parse_as_path_with_origin(as_path_str)
    return result


def parse_show_route_evpn_ethernet_segment_display_json(
    text: str,
) -> Sequence[JunosEvpnEthernetSegmentRoute]:
    """Parse the active EVPN type 1 and type 4 routes of bgp.evpn.0.

    These are the routes a PE originates for an Ethernet segment: an
    interface configured with an ``esi``, or, with EVPN-VXLAN, the type 05
    ESI Junos derives for each VTEP's VNIs.
    """
    json_obj = json.loads(remove_unused_lines(text))
    assert ROUTE_INFORMATION in json_obj
    routes: list[JunosEvpnEthernetSegmentRoute] = []
    for rib in json_obj[ROUTE_INFORMATION]:
        for table in rib.get(ROUTE_TABLE, []):
            _vrf, rib_name = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib_name != "bgp.evpn.0":
                continue
            for route in table.get(RT, []):
                dest = route[RT_DESTINATION][0][DATA]
                parsed = _parse_evpn_ethernet_segment_destination(dest)
                if parsed is None:
                    continue
                route_type, rd, esi = parsed
                for entry in route[RT_ENTRY]:
                    if not convert_active(entry[ACTIVE_TAG][0].get(DATA, None)):
                        continue
                    routes.append(
                        JunosEvpnEthernetSegmentRoute(
                            route_type=route_type,
                            route_distinguisher=rd,
                            esi=esi,
                            destination=dest.split("/")[0],
                            protocol=entry[PROTOCOL_NAME][0][DATA],
                        )
                    )
    return routes


def parse_show_route_evpn_inclusive_multicast_display_json(
    text: str,
) -> Sequence[JunosEvpnInclusiveMulticastRoute]:
    """Parse the active EVPN type 3 (inclusive multicast) routes of bgp.evpn.0.

    A PE originates one for each EVPN instance, or EVPN-VXLAN VNI, it takes
    part in, and receives those of the other PEs.
    """
    json_obj = json.loads(remove_unused_lines(text))
    assert ROUTE_INFORMATION in json_obj
    routes: list[JunosEvpnInclusiveMulticastRoute] = []
    for rib in json_obj[ROUTE_INFORMATION]:
        for table in rib.get(ROUTE_TABLE, []):
            _vrf, rib_name = _parse_table_header(table[TABLE_NAME][0][DATA])
            if rib_name != "bgp.evpn.0":
                continue
            for route in table.get(RT, []):
                dest = route[RT_DESTINATION][0][DATA]
                parsed = _parse_evpn_type3_destination(dest)
                if parsed is None:
                    continue
                rd, ethernet_tag, originator_ip = parsed
                for entry in route[RT_ENTRY]:
                    if not convert_active(entry[ACTIVE_TAG][0].get(DATA, None)):
                        continue
                    routes.append(
                        JunosEvpnInclusiveMulticastRoute(
                            route_distinguisher=rd,
                            ethernet_tag=ethernet_tag,
                            originator_ip=originator_ip,
                            destination=dest.split("/")[0],
                            protocol=entry[PROTOCOL_NAME][0][DATA],
                        )
                    )
    return routes


def _parse_evpn_type3_destination(dest: str) -> tuple[str, int, str] | None:
    """Parse an EVPN type 3 destination into (RD, Ethernet tag, originator IP).

    Format: 3:<RD>::<ethernet-tag>::<originator-ip>/248
    Example: 3:10.255.0.2:100::100::10.255.0.2/248
    Returns: ("10.255.0.2:100", 100, "10.255.0.2")
    An IPv6 originator, whose address itself has "::", is not handled.
    """
    if not dest.startswith("3:"):
        return None
    parts = dest.split("/")[0].split("::")
    if len(parts) != 3:
        return None
    rd = parts[0][2:]
    try:
        ethernet_tag = int(parts[1])
    except ValueError:
        return None
    return rd, ethernet_tag, parts[2]


def _parse_evpn_ethernet_segment_destination(
    dest: str,
) -> tuple[int, str, str] | None:
    """Parse an EVPN type 1 or type 4 destination into (type, RD, ESI).

    Formats (Junos prints the ESI in hex without its leading zeros):
      1:<RD>::<ESI>::<ethernet-tag>/192
      4:<RD>::<ESI>:<originator-ip>/296
    The ESI is returned as 20 hex digits.
    Example: 4:10.255.0.2:0::112233445566778899:10.255.0.2/296
    Returns: (4, "10.255.0.2:0", "00112233445566778899")
    """
    if not (dest.startswith("1:") or dest.startswith("4:")):
        return None
    parts = dest.split("::")
    if len(parts) < 2:
        return None
    route_type = int(dest[0])
    rd = parts[0][2:]
    esi = parts[1].split(":")[0] if route_type == 4 else parts[1]
    return route_type, rd, esi.lower().zfill(20)


def _parse_evpn_type5_destination(dest: str) -> tuple[str, str] | None:
    """Parse EVPN Type 5 destination into (RD, network).

    Format: 5:<RD>::0::<prefix>::<len>
    Example: 5:172.16.0.100:10000::0::192.168.99.0::24
    Returns: ("172.16.0.100:10000", "192.168.99.0/24")
    """
    if not dest.startswith("5:"):
        return None
    parts = dest.split("::")
    if len(parts) < 4:
        return None
    rd = parts[0][2:]  # strip "5:"
    prefix = parts[2]
    prefix_len = parts[3]
    return rd, f"{prefix}/{prefix_len}"


def _get_evpn_routes(route_json_obj: list[Any]) -> list[JunosEvpnRoute]:
    evpn_routes: list[JunosEvpnRoute] = []
    for route in route_json_obj:
        assert RT_DESTINATION in route
        assert len(route[RT_DESTINATION]) == 1
        dest = route[RT_DESTINATION][0][DATA]
        parsed = _parse_evpn_type5_destination(dest)
        if parsed is None:
            continue
        rd, network = parsed

        for entry in route[RT_ENTRY]:
            assert ACTIVE_TAG in entry
            assert PROTOCOL_NAME in entry
            assert PREFERENCE in entry
            active = convert_active(entry[ACTIVE_TAG][0].get(DATA, None))
            if not active:
                continue
            protocol = entry[PROTOCOL_NAME][0][DATA]
            admin = entry[PREFERENCE][0][DATA]
            as_path: tuple[int, ...] | None = None
            origin_type: str | None = None
            if "as-path" in entry:
                as_path, origin_type = _parse_as_path_with_origin(
                    entry["as-path"][0][DATA]
                )
            else:
                # Junos prints no AS path for a route it originates, even one
                # it advertises with a non-empty path.
                assert protocol == "EVPN", f"{dest}: {protocol} route has no as-path"
            local_preference = entry.get("local-preference", [{}])[0].get(DATA, None)

            next_hop_ip = None
            next_hop_int = None
            if NH in entry:
                for nh in entry[NH]:
                    next_hop_ip = nh.get(TO, [{}])[0].get(DATA, None)
                    via_key = VIA if VIA in nh else NH_LOCAL_INTERFACE
                    if via_key in nh:
                        next_hop_int = nh[via_key][0][DATA]

            evpn_routes.append(
                JunosEvpnRoute(
                    network=network,
                    route_distinguisher=rd,
                    vrf="default",
                    protocol=protocol,
                    next_hop_ip=next_hop_ip,
                    next_hop_int=next_hop_int,
                    active=active,
                    admin=admin,
                    local_preference=local_preference,
                    as_path=as_path,
                    origin_type=origin_type,
                )
            )
    return evpn_routes


def _parse_as_path_with_origin(as_path_str: str) -> tuple[tuple[int, ...], str]:
    """Parse AS path string containing both path and origin type."""
    if not as_path_str.strip():
        return ((), "I")
    parts = as_path_str.split()
    if parts and parts[-1] in ("I", "E", "?"):
        origin = parts[-1]
        as_nums = parts[:-1]
    else:
        origin = "I"
        as_nums = parts
    try:
        return (tuple(int(x) for x in as_nums if x), origin)
    except ValueError:
        return ((), origin)


def convert_active(active_tag: str | None) -> bool:
    # * = active for both routing and forwarding
    # @ = routing use only (EVPN contributes to routing table but not FIB)
    # # = forwarding use only
    if active_tag in ("*", "@", "#"):
        return True
    elif active_tag is None:
        return False
    else:
        raise Exception(f"'{active_tag}' is not expected active tag")
