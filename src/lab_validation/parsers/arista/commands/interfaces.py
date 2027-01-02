import json
from collections.abc import Sequence
from typing import Any

from ..models.interfaces import AristaInterface

INTERFACES = "interfaces"
MTU = "mtu"
NAME = "name"
BANDWIDTH = "bandwidth"
LINE_PROTOCOL_STATUS = "lineProtocolStatus"
INTERFACE_STATUS = "interfaceStatus"
INTERFACE_ADDRESS = "interfaceAddress"
UNNUMBERED_INTF = "unnumberedIntf"
PRIMARY_IP = "primaryIp"
SECONDARY_IPS = "secondaryIpsOrderedList"
# `ip address virtual` addresses. primaryIp is then 0.0.0.0/0.
VIRTUAL_IP = "virtualIp"
VIRTUAL_SECONDARY_IPS = "virtualSecondaryIpsOrderedList"


def parse_show_interfaces_json(text: str) -> Sequence[AristaInterface]:
    json_obj = json.loads(text)
    interfaces: list[AristaInterface] = []
    assert INTERFACES in json_obj, f"{json_obj} does not have key {INTERFACES}"
    for iface_name in json_obj[INTERFACES]:
        interfaces.append(parse_interface(json_obj[INTERFACES][iface_name]))
    return interfaces


def parse_interface(json_obj: dict[Any, Any]) -> AristaInterface:
    for key in [
        MTU,
        NAME,
        BANDWIDTH,
        LINE_PROTOCOL_STATUS,
        INTERFACE_STATUS,
        INTERFACE_ADDRESS,
    ]:
        assert key in json_obj, f"{json_obj} does not have key {key}"

    return AristaInterface(
        name=json_obj[NAME],
        mtu=json_obj[MTU],
        bandwidth=json_obj[BANDWIDTH],
        line=json_obj[LINE_PROTOCOL_STATUS] == "up",
        # Other values, e.g., notconnect and errdisabled, are of ports that
        # are not shut down.
        admin_up=json_obj[INTERFACE_STATUS] != "disabled",
        prefixes=_parse_prefixes(json_obj[INTERFACE_ADDRESS]),
    )


def _parse_prefixes(entries: list[dict[str, Any]]) -> tuple[str, ...]:
    """The interface's own IPv4 addresses, from its `interfaceAddress`."""
    prefixes: list[str] = []
    for entry in entries:
        # primaryIp is the lender's address, which the interface does not own.
        if UNNUMBERED_INTF in entry:
            continue
        for address in [
            entry[PRIMARY_IP],
            *entry[SECONDARY_IPS],
            entry[VIRTUAL_IP],
            *entry[VIRTUAL_SECONDARY_IPS],
        ]:
            # EOS prints 0.0.0.0/0 for an address that is not set.
            if address["address"] != "0.0.0.0":
                prefixes.append(f"{address['address']}/{address['maskLen']}")
    return tuple(prefixes)


SWITCHPORTS = "switchports"
SWITCHPORT_INFO = "switchportInfo"
ENABLED = "enabled"
MODE = "mode"

# EOS `switchportInfo.mode` values whose Batfish SwitchportMode is not simply
# the upper-cased EOS value.
_EOS_TO_BATFISH_SWITCHPORT_MODE = {
    "dot1qTunnel": "DOT1Q_TUNNEL",
}


def parse_show_interfaces_switchport_json(text: str) -> dict[str, str]:
    """Parses `show interfaces switchport | json`.

    Returns the switchport mode EOS reports for each interface that is a
    switchport, in Batfish's SwitchportMode spelling (ACCESS, TRUNK, ...).
    Interfaces that are not switchports (routed ports, loopbacks, SVIs) are
    absent from EOS's output, and so from the result.
    """
    json_obj = json.loads(text)
    assert SWITCHPORTS in json_obj, f"{json_obj} does not have key {SWITCHPORTS}"
    modes: dict[str, str] = {}
    for iface_name, sp in json_obj[SWITCHPORTS].items():
        if not sp.get(ENABLED, True):
            modes[iface_name] = "NONE"
            continue
        mode = sp[SWITCHPORT_INFO][MODE]
        modes[iface_name] = _EOS_TO_BATFISH_SWITCHPORT_MODE.get(mode, mode.upper())
    return modes
