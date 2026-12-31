import json
import logging
import re
from collections.abc import Sequence

from ..models.interfaces import JunosInterface, JunosInterfaceState
from .utils import remove_unused_lines

_bandwidth_map = {"k": 1000, "m": 1000000, "g": 1000000000}


def parse_show_interfaces_json(text: str) -> Sequence[JunosInterface]:
    json_obj = json.loads(remove_unused_lines(text))
    interfaces: list[JunosInterface] = []
    for iface_data in json_obj["interface-information"][0]["physical-interface"]:
        admin_physical = _get_admin(iface_data["admin-status"][0]["data"])
        line_physical = _get_line(iface_data["oper-status"][0]["data"])
        junos_interface = JunosInterface(
            name=iface_data["name"][0]["data"],
            state=JunosInterfaceState(admin=admin_physical, line=line_physical),
            speed=_to_bandwidth(iface_data.get("speed", [{}])[0].get("data", None)),
            bandwidth=_to_bandwidth(
                iface_data.get("bandwidth", [{}])[0].get("data", None)
            ),
            mtu=iface_data.get("mtu", [{}])[0].get("data", None),
            interface_type="Physical interface",
            description=_get_description(iface_data),
            snmp_traps=_get_snmp_traps(iface_data),
        )
        interfaces.append(junos_interface)
        for logical_iface_data in iface_data.get("logical-interface", []):
            assert "if-config-flags" in logical_iface_data
            admin_logical, line_logical = _get_admin_logical(
                logical_iface_data.get("if-config-flags")[0],
                admin_physical,
                line_physical,
            )
            junos_interface = JunosInterface(
                name=logical_iface_data["name"][0]["data"],
                state=JunosInterfaceState(admin=admin_logical, line=line_logical),
                speed=_to_bandwidth(iface_data.get("speed", [{}])[0].get("data", None)),
                bandwidth=_to_bandwidth(
                    logical_iface_data.get("logical-interface-bandwidth", [{}])[0].get(
                        "data", None
                    )
                ),
                mtu=logical_iface_data.get("address-family", [{}])[0]
                .get("mtu", [{}])[0]
                .get("data", None),
                interface_type="Logical interface",
                addressless=_is_addressless(logical_iface_data),
                lag_member=_is_lag_member(logical_iface_data),
                description=_get_description(logical_iface_data),
                snmp_traps=_get_snmp_traps(logical_iface_data),
                inet_mtu=_inet_mtu(logical_iface_data),
                switchport_mode=_switchport_mode(logical_iface_data),
            )
            interfaces.append(junos_interface)
    return interfaces


def _get_description(iface_data: dict) -> str | None:
    description: str | None = iface_data.get("description", [{}])[0].get("data")
    if description is None:
        return None
    return _decode_byte_references(description)


# Junos `| display json` prints each byte of a description that is not ASCII
# as a numeric character reference of the byte, not of the character:
# "café" is `caf&#195;&#169;`.
_BYTE_REFERENCES = re.compile(r"(?:&#\d+;)+")


def _decode_byte_references(text: str) -> str:
    """Decode each run of `&#N;` references as the UTF-8 bytes it stands for.

    A byte that is not part of valid UTF-8, as Junos stores when it rejects a
    non-ASCII character outside quotes, becomes `\\xNN`, as `show configuration`
    prints it."""

    def decode(match: re.Match[str]) -> str:
        values = [int(v) for v in re.findall(r"\d+", match.group(0))]
        assert all(v < 256 for v in values), f"not a byte reference: {match.group(0)}"
        return bytes(values).decode("utf-8", "backslashreplace")

    return _BYTE_REFERENCES.sub(decode, text)


def _get_snmp_traps(iface_data: dict) -> bool | None:
    """Whether the interface flags include SNMP-Traps (`iff-snmp-traps`).

    None if the interface has no flags: devices print them on every port
    and unit, but the unit tests' minimal outputs leave them off ports."""
    flags = iface_data.get("if-config-flags")
    if flags is None:
        return None
    return "iff-snmp-traps" in flags[0]


def _is_addressless(logical_iface_data: dict) -> bool:
    return all(
        local["data"].startswith("fe80:")
        for family in logical_iface_data.get("address-family", [])
        for address in family.get("interface-address", [])
        for local in address.get("ifa-local", [])
    )


def _inet_mtu(logical_iface_data: dict) -> int | None:
    for family in logical_iface_data.get("address-family", []):
        names = [n["data"] for n in family.get("address-family-name", [])]
        if names != ["inet"]:
            continue
        # A word ("Unlimited") is not compared.
        for mtu in family.get("mtu", []):
            return int(mtu["data"]) if mtu["data"].isdigit() else None
    return None


def _switchport_mode(logical_iface_data: dict) -> str | None:
    if any(
        e["data"] == "VLAN-Bridge" for e in logical_iface_data.get("encapsulation", [])
    ):
        return None
    for family in logical_iface_data.get("address-family", []):
        names = [n["data"] for n in family.get("address-family-name", [])]
        # "bridge" on MX, "eth-switch" on QFX.
        if names not in (["bridge"], ["eth-switch"]):
            continue
        flags = family.get("address-family-flags", [{}])[0]
        return "TRUNK" if "ifff-port-mode-trunk" in flags else "ACCESS"
    return "NONE"


def _is_lag_member(logical_iface_data: dict) -> bool:
    return any(
        name["data"] == "aenet"
        for family in logical_iface_data.get("address-family", [])
        for name in family.get("address-family-name", [])
    )


def _get_admin(admin_status: str) -> bool:
    if admin_status == "up":
        return True
    assert admin_status == "down"
    return False


def _get_line(line_status: str) -> bool:
    if line_status == "up":
        return True
    assert line_status == "down"
    return False


def _get_admin_logical(
    admin_status: dict, admin: bool, line: bool
) -> tuple[bool, bool]:
    if "iff-hardware-down" in admin_status:
        return True, False
    elif "iff-device-down" in admin_status:
        return True, False
    elif "iff-up" in admin_status:
        return True, True
    elif "iff-down" in admin_status:
        return False, False
    else:
        return admin, line


def _to_bandwidth(bw: str | None) -> int | None:
    if bw is None:
        return None
    bw = bw.lower()
    logger = logging.getLogger(__name__)
    match = re.fullmatch(r"([0-9]+)([gmk])bps", bw)
    if match is None:
        logger.warning(f"Did not recognize bandwidth:{bw}")
        return None
    return int(match[1]) * _bandwidth_map[match[2]]
