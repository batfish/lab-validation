"""Parser for IOS-XE "show ip eigrp [vrf NAME] neighbors"."""

import re

import attr

from ...common.utils import convert_cisco_intf_name

# "EIGRP-IPv4 Neighbors for AS(1)" or, in named mode, "EIGRP-IPv4 VR(name)
# Address-Family Neighbors for AS(1)"; a VRF other than the default follows
# on the same line or the next.
_HEADER = re.compile(
    r"EIGRP-IPv4 (?:VR\(\S+\) Address-Family )?Neighbors for AS\(\d+\)"
    r"(?:\s+VRF\((?P<vrf>\S+)\))?\s*"
)
_VRF_LINE = re.compile(r"\s+VRF\((?P<vrf>\S+)\)\s*")
# H, address, interface, hold, uptime, SRTT, RTO, Q count, sequence number.
_NEIGHBOR = re.compile(
    r"\d+\s+(?P<address>\d+\.\d+\.\d+\.\d+)\s+(?P<interface>\S+)\s+"
    r"\d+\s+\S+\s+\d+\s+\d+\s+\d+\s+\d+\s*"
)
_COLUMN_TITLES = re.compile(r"H\s+Address\s+Interface\s.*|\s+\(sec\)\s+\(ms\).*")


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IosEigrpNeighbor:
    """One EIGRP neighbor."""

    vrf: str
    address: str
    interface: str


def parse_show_ip_eigrp_neighbors(text: str) -> list[IosEigrpNeighbor]:
    """Returns the neighbors of every EIGRP process the output lists.

    The output for a VRF that does not exist, or whose process has no router
    ID, lists none.
    """
    neighbors: list[IosEigrpNeighbor] = []
    vrf: str | None = None
    for line in text.splitlines():
        if not line.strip() or _COLUMN_TITLES.fullmatch(line):
            continue
        if line.startswith("%VRF ") or line.startswith("% No usable Router-ID"):
            continue
        if m := _HEADER.fullmatch(line):
            vrf = m["vrf"] or "default"
        elif m := _VRF_LINE.fullmatch(line):
            vrf = m["vrf"]
        else:
            m = _NEIGHBOR.fullmatch(line)
            assert m is not None and vrf is not None, (
                f"Unexpected line in show ip eigrp neighbors: {line!r}"
            )
            neighbors.append(
                IosEigrpNeighbor(
                    vrf=vrf,
                    address=m["address"],
                    interface=convert_cisco_intf_name(m["interface"]),
                )
            )
    return neighbors
