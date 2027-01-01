"""Parser for FRR "show bgp l2vpn evpn route type prefix".

Each path is three lines: the route, then its next hop, metric, local
preference, weight, and AS path in the header's fixed-width columns, then its
extended communities.
"""

import re

from lab_validation.parsers.frr.models.routes import FrrEvpnType5Route

_ROUTE = re.compile(
    r"^ (?P<valid>[*sdhSRu ])(?P<selected>[>= ])(?P<internal>[i ]) "
    r"\[5\]:\[\d+\]:\[(?P<length>\d+)\]:\[(?P<address>[^]]+)\]"
)
_ORIGINS = {"i": "igp", "e": "egp", "?": "incomplete"}


def parse_show_bgp_l2vpn_evpn_route_type_prefix(
    text: str,
) -> list[FrrEvpnType5Route]:
    """Returns every EVPN type-5 path."""
    routes: list[FrrEvpnType5Route] = []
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
        m = _ROUTE.match(line)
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
            FrrEvpnType5Route(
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
