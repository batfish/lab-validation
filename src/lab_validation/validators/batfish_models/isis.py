"""IS-IS interface level settings (from Batfish's viModel)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class IsisInterfaceLevelTimers:
    """The hello interval and hold time Batfish has for one IS-IS level of
    one interface, in seconds. None is a value Batfish leaves unset."""

    node: str
    interface: str
    level: int
    hello_interval: int | None
    hold_time: int | None
    mode: str | None
