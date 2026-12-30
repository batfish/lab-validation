"""BGP session state data model (Batfish bgpSessionStatus)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class BgpSessionState:
    """Whether one BGP session of a node is established.

    It is one row of Batfish's bgpSessionStatus, or one neighbor a device
    lists. ``remote_ip`` is a prefix for a Batfish listen range that no peer
    matched.
    """

    vrf: str
    remote_ip: str
    established: bool
