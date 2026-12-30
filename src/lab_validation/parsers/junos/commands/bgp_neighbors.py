"""Parser for Junos "show bgp neighbor | display json"."""

import json

import attr

from .utils import remove_unused_lines


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosBgpNeighbor:
    """One BGP neighbor."""

    vrf: str
    peer_address: str
    state: str


def parse_show_bgp_neighbor_display_json(text: str) -> list[JunosBgpNeighbor]:
    """Returns the neighbors of every routing instance.

    The "master" instance is returned as VRF "default".
    """
    data = json.loads(remove_unused_lines(text))
    if "output" in data:
        assert data["output"] == [{"data": "BGP is not running"}], data["output"]
        return []
    neighbors = []
    for information in data["bgp-information"]:
        # A device with BGP running and no neighbor has no "bgp-peer".
        for peer in information.get("bgp-peer", []):
            instance = peer["peer-cfg-rti"][0]["data"]
            neighbors.append(
                JunosBgpNeighbor(
                    vrf="default" if instance == "master" else instance,
                    # "10.0.0.1+179" carries the peer's port.
                    peer_address=peer["peer-address"][0]["data"].split("+")[0],
                    state=peer["peer-state"][0]["data"],
                )
            )
    return neighbors
