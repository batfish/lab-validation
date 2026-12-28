import json
import re
from collections.abc import Sequence

from ..models.interfaces import SrosInterface

# Top-level key in `info json /state router "Base" interface` output.
_INTERFACE = "nokia-state:interface"

# One IES row of `show router interface`: name, Adm, Opr(v4/v6), and Mode, then
# the address on the next line. A long name is on a line of its own.
_IES_ROW = re.compile(
    r"^(?P<name>\S+)\s+(?:Up|Down)\s+(?P<oper>Up|Down)/(?:Up|Down)\s+IES\s.*"
    r"(?:\n\s+(?P<prefix>\d+\.\d+\.\d+\.\d+/\d+))?",
    re.MULTILINE,
)


def parse_ies_interfaces_show(text: str) -> Sequence[SrosInterface]:
    """Parse the IES interfaces out of ``show router interface``.

    IES interfaces are in the Base router, but ``info json /state router "Base"
    interface`` does not list them.
    """
    interfaces: list[SrosInterface] = []
    for m in _IES_ROW.finditer(text):
        up = m["oper"] == "Up"
        prefix = m["prefix"]
        interfaces.append(
            SrosInterface(
                name=m["name"],
                oper_up=up,
                ipv4_up=up,
                primary_address=prefix.split("/")[0] if prefix else None,
                prefix=prefix,
            )
        )
    return interfaces


def parse_interface_state_json(text: str) -> Sequence[SrosInterface]:
    """Parse ``info json /state router "Base" interface`` into SrosInterfaces.

    An empty object (``{}``) is the valid response for an instance with no
    interfaces (e.g. a VPRN whose interface state path returns nothing) and
    yields no interfaces.
    """
    obj = json.loads(text)
    if not obj:
        return []
    assert _INTERFACE in obj, f"missing '{_INTERFACE}' in interface state"
    interfaces: list[SrosInterface] = []
    for entry in obj[_INTERFACE]:
        ipv4 = entry.get("ipv4", {})
        primary = ipv4.get("primary", {})
        interfaces.append(
            SrosInterface(
                name=entry["interface-name"],
                oper_up=entry["oper-state"] == "up",
                ipv4_up=ipv4.get("oper-state") == "up",
                primary_address=primary.get("oper-address"),
                if_index=entry.get("if-index"),
                mtu=entry.get("oper-ip-mtu"),
            )
        )
    return interfaces
