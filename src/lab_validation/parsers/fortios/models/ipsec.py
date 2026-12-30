import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FortiosIpsecTunnel:
    """One tunnel in 'get vpn ipsec tunnel summary'."""

    name: str
    # Phase-2 selectors.
    selectors_total: int
    selectors_up: int
