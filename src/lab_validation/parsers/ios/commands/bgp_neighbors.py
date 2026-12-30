"""Parser for IOS-XE "show ip bgp all neighbor"."""

import re

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IosBgpNeighbor:
    """One listing of a BGP neighbor."""

    vrf: str
    neighbor: str
    state: str


def parse_show_ip_bgp_all_neighbor(text: str) -> list[IosBgpNeighbor]:
    """Returns every listing of a neighbor, with its VRF and state.

    A neighbor configured in several address families is listed once per
    family. Also parses IOS XR "show bgp all all neighbors" (no comma after
    the address) and ASA "show bgp neighbors". A dynamic neighbor's address
    is preceded by "*", which is removed.
    """
    neighbors: list[IosBgpNeighbor] = []
    header: tuple[str, str] | None = None
    for line in text.splitlines():
        m = re.match(r"BGP neighbor is \*?([^\s,]+)(?:,\s+vrf ([^\s,]+))?", line)
        if m:
            header = (m.group(2) or "default", m.group(1))
            continue
        m = re.match(r"\s+BGP state = (\w+)", line)
        if m:
            assert header is not None, line
            vrf, neighbor = header
            neighbors.append(
                IosBgpNeighbor(vrf=vrf, neighbor=neighbor, state=m.group(1))
            )
    return neighbors
