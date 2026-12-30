"""Parser for NX-OS "show ip eigrp neighbors detail vrf all"."""

import re

import attr

from .utils import to_interface_name

_HEADER = re.compile(r"IP-EIGRP neighbors for process \S+ VRF (?P<vrf>\S+)\s*")
# H, address, interface, hold, uptime, SRTT, RTO, Q count, sequence number.
_NEIGHBOR = re.compile(
    r"\d+\s+(?P<address>\d+\.\d+\.\d+\.\d+)\s+(?P<interface>\S+)\s+"
    r"\d+\s+\S+\s+\d+\s+\d+\s+\d+\s+\d+\s*"
)
_COLUMN_TITLES = re.compile(r"H\s+Address\s+Interface\s.*")


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class NxosEigrpNeighbor:
    """One EIGRP neighbor."""

    vrf: str
    address: str
    interface: str


def parse_show_ip_eigrp_neighbors_detail(text: str) -> list[NxosEigrpNeighbor]:
    """Returns the neighbors of every EIGRP process in every VRF.

    The indented lines of detail under each neighbor are not read.
    """
    neighbors: list[NxosEigrpNeighbor] = []
    vrf: str | None = None
    for line in text.splitlines():
        # Indented lines are the second column title line and the details.
        if not line.strip() or line[0].isspace() or _COLUMN_TITLES.fullmatch(line):
            continue
        if m := _HEADER.fullmatch(line):
            vrf = m["vrf"]
            continue
        m = _NEIGHBOR.fullmatch(line)
        assert m is not None and vrf is not None, (
            f"Unexpected line in show ip eigrp neighbors detail: {line!r}"
        )
        neighbors.append(
            NxosEigrpNeighbor(
                vrf=vrf,
                address=m["address"],
                interface=to_interface_name(m["interface"]),
            )
        )
    return neighbors
