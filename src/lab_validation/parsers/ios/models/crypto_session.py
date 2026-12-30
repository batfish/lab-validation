import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IosCryptoSession:
    """One session in 'show crypto session detail'."""

    # A tunnel interface, the interface of a crypto map, or "(unknown)".
    interface: str
    status: str
