import attr


def _optional_bw(x: str | None) -> int | str | None:
    if x is None:
        return None
    try:
        return int(x)
    except ValueError:
        return x


@attr.s(frozen=True, auto_attribs=True)
class JunosInterfaceState:
    """Runtime interface state."""

    admin: bool
    line: bool


@attr.s(frozen=True, auto_attribs=True)
class JunosInterface:
    """Captures runtime properties of an interface."""

    name: str
    state: JunosInterfaceState
    speed: int | None
    bandwidth: int | None  # in bits per second
    mtu: int | str | None = attr.ib(converter=_optional_bw)  # in bytes
    interface_type: str
    # A logical interface with no address other than IPv6 link-local.
    addressless: bool = attr.ib(default=False, eq=False)
    # A logical unit that binds a member port to an aggregated Ethernet
    # bundle (address family "aenet"). Junos creates it on each member.
    lag_member: bool = attr.ib(default=False, eq=False)
    # The description Junos applies to the interface, from its own stanza or
    # from an interface-range it is a member of. None if it has none.
    description: str | None = None
