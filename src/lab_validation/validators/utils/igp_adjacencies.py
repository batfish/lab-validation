"""Comparison of the OSPF and EIGRP neighbors of a device with Batfish's."""

from collections.abc import Sequence
from typing import Any

import attr

from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency

# Neighbors over the management network, which Batfish has no model of.
MANAGEMENT_VRFS = frozenset({"management", "clab-mgmt"})
MANAGEMENT_INTERFACE = "mgmt0"


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class DeviceIgpNeighbor:
    """One neighbor a device lists.

    ``adjacent`` is None when the device's state is right with or without an
    edge in Batfish.
    """

    protocol: str
    interface: str
    address: str
    state: str
    adjacent: bool | None


def compare_igp_adjacencies(
    device: Sequence[DeviceIgpNeighbor], batfish: Sequence[IgpAdjacency]
) -> dict[Any, Any]:
    """Fails each adjacency that one side only has.

    A neighbor matches an edge of the same protocol and local interface whose
    remote interface has the neighbor's address. Management interfaces are
    left out.
    """
    device = [n for n in device if n.interface.lower() != MANAGEMENT_INTERFACE]
    batfish = [
        a
        for a in batfish
        if a.vrf not in MANAGEMENT_VRFS and a.interface.lower() != MANAGEMENT_INTERFACE
    ]
    failures: dict[Any, Any] = {}

    for n in device:
        if n.adjacent and not any(_matches(n, a) for a in batfish):
            failures[_describe(n.protocol, n.interface, n.address)] = (
                f"on the device only (state {n.state})"
            )

    for a in batfish:
        listed = [n for n in device if _matches(n, a)]
        if any(n.adjacent is not False for n in listed):
            continue
        if listed:
            address = listed[0].address
            state = f"the device has it in state {listed[0].state}"
        else:
            # A remote interface with no address matches no neighbor.
            address = a.neighbor_ips[0] if a.neighbor_ips else "(no address)"
            state = "the device does not list it"
        failures[_describe(a.protocol, a.interface, address)] = (
            f"in Batfish only ({state})"
        )

    return failures


def _matches(neighbor: DeviceIgpNeighbor, adjacency: IgpAdjacency) -> bool:
    return (
        neighbor.protocol == adjacency.protocol
        and neighbor.interface.lower() == adjacency.interface.lower()
        and neighbor.address in adjacency.neighbor_ips
    )


def _describe(protocol: str, interface: str, address: str) -> str:
    return f"{protocol} neighbor {address} on {interface.lower()}"
