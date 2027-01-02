"""Parser for EOS "show ip ospf neighbor | json"."""

import json

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AristaOspfNeighbor:
    """One OSPF neighbor, in any VRF and instance."""

    address: str
    interface: str
    state: str


def parse_show_ip_ospf_neighbor_json(text: str) -> list[AristaOspfNeighbor]:
    """Returns the neighbors of every VRF, none if OSPF is not running."""
    return [
        AristaOspfNeighbor(
            address=neighbor["interfaceAddress"],
            interface=neighbor["interfaceName"],
            state=neighbor["adjacencyState"],
        )
        for vrf in json.loads(text)["vrfs"].values()
        for instance in vrf["instList"].values()
        for neighbor in instance["ospfNeighborEntries"]
    ]
