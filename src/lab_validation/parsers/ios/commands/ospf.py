"""Parser for IOS and IOS-XE "show ip ospf neighbor"."""

import re

import attr

from ...common.utils import convert_cisco_intf_name

# Neighbor ID, priority, state/role ("FULL/DR", or "FULL/  -" on a
# point-to-point link), dead time, address, and interface.
_NEIGHBOR = re.compile(
    r"(?P<neighbor_id>\d+\.\d+\.\d+\.\d+)\s+\d+\s+"
    r"(?P<state>[A-Z0-9]+)/\s*(?P<role>DR|BDR|DROTHER|-)\s+"
    r"(?:\d+:\d+:\d+|-)\s+"
    r"(?P<address>\d+\.\d+\.\d+\.\d+)\s+"
    r"(?P<interface>\S+)\s*"
)


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IosOspfNeighbor:
    """One OSPF neighbor. role is "-" on a point-to-point link."""

    neighbor_id: str
    state: str
    role: str
    address: str
    interface: str


def parse_show_ip_ospf_neighbor(text: str) -> list[IosOspfNeighbor]:
    """Returns the neighbors of every OSPF process, in all VRFs."""
    neighbors: list[IosOspfNeighbor] = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("Neighbor ID "):
            continue
        m = _NEIGHBOR.fullmatch(line)
        assert m is not None, f"Unexpected line in show ip ospf neighbor: {line!r}"
        neighbors.append(
            IosOspfNeighbor(
                neighbor_id=m["neighbor_id"],
                state=m["state"],
                role=m["role"],
                address=m["address"],
                interface=convert_cisco_intf_name(m["interface"]),
            )
        )
    return neighbors
