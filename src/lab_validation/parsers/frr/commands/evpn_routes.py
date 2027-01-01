"""Parsers for FRR "show bgp l2vpn evpn route type prefix" and "... type
multicast", which print type-5 and type-3 routes in the same layout.

Each path is three lines: the route, then its next hop, metric, local
preference, weight, and AS path in the header's fixed-width columns, then its
extended communities.
"""

import re

from lab_validation.parsers.frr.models.routes import (
    FrrEvpnType3Route,
    FrrEvpnType5Route,
)


def _route_pattern(route_type: int) -> re.Pattern[str]:
    # [5]:[EthTag]:[IPlen]:[IP] and [3]:[EthTag]:[IPlen]:[OrigIP]
    return re.compile(
        r"^ (?P<valid>[*sdhSRu ])(?P<selected>[>= ])(?P<internal>[i ]) "
        rf"\[{route_type}\]:\[\d+\]:\[(?P<length>\d+)\]:\[(?P<address>[^]]+)\]"
    )


_TYPE5_ROUTE = _route_pattern(5)
_TYPE3_ROUTE = _route_pattern(3)
_ORIGINS = {"i": "igp", "e": "egp", "?": "incomplete"}


def parse_show_bgp_l2vpn_evpn_route_type_prefix(
    text: str,
) -> list[FrrEvpnType5Route]:
    """Returns every EVPN type-5 path."""
    return _parse_evpn_routes(text, _TYPE5_ROUTE, FrrEvpnType5Route)


def parse_show_bgp_l2vpn_evpn_route_type_multicast(
    text: str,
) -> list[FrrEvpnType3Route]:
    """Returns every EVPN type-3 (inclusive multicast) path."""
    return _parse_evpn_routes(text, _TYPE3_ROUTE, FrrEvpnType3Route)


def _parse_evpn_routes[R: FrrEvpnType5Route](
    text: str, pattern: re.Pattern[str], route_class: type[R]
) -> list[R]:
    routes: list[R] = []
    lines = iter(text.splitlines())
    rd: str | None = None
    displayed: int | None = None
    for line in lines:
        if line.startswith("Route Distinguisher: "):
            rd = line.removeprefix("Route Distinguisher: ").strip()
            continue
        if m := re.match(r"Displayed \d+ prefixes \((\d+) paths\)", line):
            displayed = int(m.group(1))
            continue
        m = pattern.match(line)
        if not m:
            continue
        assert rd is not None, f"Route before any route distinguisher: {line}"
        attributes = next(lines)
        communities = next(lines)
        assert attributes.startswith(" " * 20), attributes
        assert communities.startswith(" " * 20), communities
        local_pref = attributes[46:53].strip()
        *as_path, origin = attributes[61:].split()
        routes.append(
            route_class(
                route_distinguisher=rd,
                network=f"{m['address']}/{m['length']}",
                is_valid=m["valid"] == "*",
                is_bestpath=m["selected"] == ">",
                is_multipath=m["selected"] == "=",
                is_internal=m["internal"] == "i",
                next_hop_ip=attributes[20:].split()[0],
                metric=int(attributes[36:46].strip() or 0),
                local_preference=int(local_pref) if local_pref else None,
                weight=int(attributes[53:60]),
                as_path=tuple(int(a) for a in as_path),
                origin_type=_ORIGINS[origin],
                route_targets=frozenset(
                    c.removeprefix("RT:")
                    for c in communities.split()
                    if c.startswith("RT:")
                ),
            )
        )
    # FRR prints no summary line when there is no route to display.
    assert displayed is None or displayed == len(routes), (displayed, len(routes))
    return routes
