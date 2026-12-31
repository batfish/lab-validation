import attr


@attr.s(frozen=True, auto_attribs=True)
class JunosVlan:
    """A bridge domain or VLAN of a routing instance, with its ports."""

    instance: str
    vlan_id: int
    # The logical units that are members, up or down.
    interfaces: frozenset[str]


@attr.s(frozen=True, auto_attribs=True)
class JunosVlanName:
    """A VLAN of a routing instance by name, with its ports."""

    instance: str
    name: str
    # The logical units that are members, up or down.
    interfaces: frozenset[str]
