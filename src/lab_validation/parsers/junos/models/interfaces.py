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
    # Whether Junos sends SNMP link up/down traps for the interface: the
    # SNMP-Traps flag of its interface flags, which `no-traps` clears. None
    # if the output has no interface flags for it.
    snmp_traps: bool | None = attr.ib(default=None, eq=False)
    # The protocol MTU of family inet on a logical unit ("Protocol inet,
    # MTU: ..."), or None if the unit has no family inet or the device
    # gives no number (e.g. "Unlimited" on lo0).
    inet_mtu: int | None = attr.ib(default=None, eq=False)
    # "TRUNK", "ACCESS", or "NONE" for a logical unit. None for a physical
    # interface and for a unit of encapsulation VLAN-Bridge, which has family
    # bridge without being a switch port.
    switchport_mode: str | None = attr.ib(default=None, eq=False)
