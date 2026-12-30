"""Parser for Arista "show [ip] bgp neighbors vrf all | json"."""

import json

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AristaBgpNeighbor:
    """One BGP neighbor."""

    vrf: str
    peer_address: str
    state: str


def parse_show_ip_bgp_neighbors_vrf_all_json(
    text: str,
) -> list[AristaBgpNeighbor] | None:
    """Returns the neighbors of every VRF.

    Returns None if the device could not convert the command's output to JSON,
    in which case its neighbors are not known.
    """
    data = json.loads(text)
    if "errors" in data:
        if data["errors"] == ["This is an unconverted command"]:
            return None
        assert data["errors"] == ["BGP inactive"], data["errors"]
        return []
    return [
        AristaBgpNeighbor(
            vrf=vrf, peer_address=peer["peerAddress"], state=peer["state"]
        )
        for vrf, vrf_data in data["vrfs"].items()
        for peer in vrf_data["peerList"]
    ]
