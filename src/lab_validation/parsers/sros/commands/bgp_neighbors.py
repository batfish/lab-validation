import json
from collections.abc import Sequence

from ..models.bgp_neighbors import SrosBgpNeighbor


def parse_bgp_neighbors_json(text: str) -> Sequence[SrosBgpNeighbor]:
    """Parse ``info json /state router "Base" bgp neighbor *``."""
    obj = json.loads(text)
    # A router with no neighbors returns an empty object.
    if not obj:
        return []
    assert "nokia-state:neighbor" in obj, "missing 'nokia-state:neighbor'"
    return [
        SrosBgpNeighbor(
            peer=n["ip-address"],
            session_state=n["statistics"]["session-state"],
        )
        for n in obj["nokia-state:neighbor"]
    ]
