import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class SrosInterface:
    """Runtime properties of an SR OS router interface.

    Parsed from ``info json /state ... interface`` or ``show router interface``.
    SR OS router interfaces are L3 interfaces (the analog of an IOS/Arista
    interface that has an IP); ``oper-state`` is the operational up/down.
    ``primary_address`` is the operational IPv4 primary address (the prefix
    length is not in the interface state tree, so it is not modeled here).

    An interface is bound to a port or LAG (``port`` is set), is ``system`` or a
    loopback (``loopback`` is True), or has neither, as a routed VPLS does. The
    Base router's state tree does not contain the binding.

    The interface state tree exposes the IP MTU (``oper-ip-mtu``) but not
    bandwidth/speed/MAC — those live in the separate ``/state port`` tree, which
    this validator does not consume.
    """

    name: str
    oper_up: bool
    ipv4_up: bool
    primary_address: str | None
    # SR OS interface index; route nexthops reference it by if-index, so it is
    # used to resolve a route's egress interface back to its name.
    if_index: int | None = None
    # Operational IP MTU (oper-ip-mtu).
    mtu: int | None = None
    # "address/length", known only for an interface read from `show router
    # interface`.
    prefix: str | None = None
    # The port or LAG the interface is bound to, without the VLAN tag.
    port: str | None = None
    # The VLAN tag of the binding, None for an untagged one.
    vlan: int | None = None
    # True for `system` and loopback interfaces.
    loopback: bool = False
    # The Adm column of `show router interface`, None for an interface that is
    # not read from it.
    admin_up: bool | None = None
