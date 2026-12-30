"""IPsec session data model (Batfish ipsecSessionStatus)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IpsecSession:
    """One row of Batfish's ipsecSessionStatus for a tunnel interface.

    A tunnel has one row per candidate peer. ``status`` is Batfish's
    IpsecSessionStatus, such as IPSEC_SESSION_ESTABLISHED.
    """

    tunnel_interface: str
    status: str
