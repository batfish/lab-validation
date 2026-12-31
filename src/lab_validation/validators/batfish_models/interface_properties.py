"""Interface properties data model."""

from typing import Any

import attr


def optional_int_converter(val: Any) -> int | None:
    """Convert value to int if not None."""
    return int(val) if val is not None else None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class InterfaceProperties:
    """Network interface properties from Batfish interfaceProperties query."""

    name: str
    access_vlan: int | None = attr.ib(converter=optional_int_converter, default=None)
    active: bool
    admin_up: bool | None = None
    all_prefixes: list[str]
    allowed_vlans: str | None
    bandwidth: int
    description: str | None
    interface_type: str | None = None
    native_vlan: int | None = attr.ib(converter=optional_int_converter, default=None)
    mtu: int
    encapsulation_vlan: int | None = attr.ib(
        converter=optional_int_converter, default=None
    )
    speed: int
    switchport: bool
    switchport_mode: str | None
    vrf: str
    spanning_tree_portfast: bool | None = None
    # Whether the device sends SNMP link up/down traps for the interface.
    # Batfish's interfaceProperties has no such property yet
    # (batfish/batfish#5686), so this is None until it does.
    snmp_traps: bool | None = None
