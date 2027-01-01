"""Parser for Junos "show ospf neighbor | display json"."""

import json

import attr

from .utils import remove_unused_lines


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosOspfNeighbor:
    """One OSPF neighbor of the master instance."""

    address: str
    interface: str
    state: str


def parse_show_ospf_neighbor_display_json(text: str) -> list[JunosOspfNeighbor]:
    """Returns the neighbors, none if OSPF is not running."""
    data = json.loads(remove_unused_lines(text))
    if "output" in data:
        assert data["output"] == [{"data": "OSPF instance is not running"}], data[
            "output"
        ]
        return []
    return [
        JunosOspfNeighbor(
            address=neighbor["neighbor-address"][0]["data"],
            interface=neighbor["interface-name"][0]["data"],
            state=neighbor["ospf-neighbor-state"][0]["data"],
        )
        for information in data["ospf-neighbor-information"]
        # OSPF running with no neighbor has no "ospf-neighbor".
        for neighbor in information.get("ospf-neighbor", [])
    ]
