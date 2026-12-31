import attr


@attr.s(frozen=True, auto_attribs=True)
class JunosVlan:
    """A bridge domain or VLAN of a routing instance, with its ports."""

    instance: str
    vlan_id: int
    # The logical units that are members, up or down.
    interfaces: frozenset[str]
