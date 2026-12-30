import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class AsaInterface:
    """One interface in the output of ASA's "show interface"."""

    hardware_name: str
    nameif: str  # empty if the interface has none
    line_up: bool
    bandwidth: int  # bits per second
    prefix: str | None  # address/length, or None if unassigned

    @property
    def name(self) -> str:
        """The name routes use, and Batfish gives the interface."""
        return self.nameif or self.hardware_name
