import attr


@attr.s(frozen=True, auto_attribs=True)
class AristaInterface:
    """Captures runtime properties of an interface."""

    name: str
    bandwidth: int
    mtu: int
    line: bool
    # False only if the port is shut down.
    admin_up: bool = True
    # The interface's own IPv4 addresses, e.g., "10.0.0.1/24". An unnumbered
    # interface has none.
    prefixes: tuple[str, ...] = ()
