"""Parser for FRR "show bgp vrf all summary json"."""

import json

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrBgpPeer:
    """One peer in one VRF and address family."""

    vrf: str
    peer: str
    state: str


def parse_show_bgp_vrf_all_summary_json(text: str) -> list[FrrBgpPeer]:
    """Returns the peers of every VRF and address family.

    A peer is listed once for each address family it is configured in.
    """
    return [
        FrrBgpPeer(vrf=vrf, peer=peer, state=peer_data["state"])
        for vrf, address_families in json.loads(text).items()
        for summary in address_families.values()
        for peer, peer_data in summary["peers"].items()
    ]
