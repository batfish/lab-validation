"""OSPF and EIGRP adjacency data model (Batfish ospfEdges and eigrpEdges)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IgpAdjacency:
    """One edge of Batfish's ospfEdges or eigrpEdges, seen from its local end.

    ``vrf`` and ``interface`` are the local interface's. ``neighbor_ips`` are
    the addresses of the remote interface, primary first.
    """

    protocol: str
    vrf: str
    interface: str
    neighbor_ips: tuple[str, ...]
