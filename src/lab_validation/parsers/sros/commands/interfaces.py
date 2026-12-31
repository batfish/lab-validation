import json
import re
from collections.abc import Sequence

import attr

from ..models.interfaces import SrosInterface

# Top-level key in `info json /state router "Base" interface` output.
_INTERFACE = "nokia-state:interface"

# One row of `show router interface`: name, Adm, Opr(v4/v6), Mode, and
# Port/SapId, then the address on the next line. A long name is on a line of its
# own. Base router interfaces have Mode "Network".
_ROW = re.compile(
    r"^(?P<name>\S+)\s+(?P<admin>Up|Down)\s+(?P<oper>Up|Down)/(?:Up|Down)\s+"
    r"(?P<mode>Network|IES)[ \t]+(?P<binding>\S+)[ \t]*$"
    r"(?:\n\s+(?P<prefix>\d+\.\d+\.\d+\.\d+/\d+))?",
    re.MULTILINE,
)

# A port or LAG, with no VLAN tag or one.
_PORT = re.compile(r"(?P<port>\d+/\d+/(?:c\d+/)?\d+|lag-\d+)(?::(?P<vlan>\d+))?")


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class SrosBinding:
    """What an interface is bound to, as the fields of SrosInterface."""

    port: str | None = None
    vlan: int | None = None
    loopback: bool = False


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class SrosShowRow:
    """The row of one interface in ``show router interface``."""

    admin_up: bool
    binding: SrosBinding


def _parse_port(text: str) -> SrosBinding:
    """Parse a port or SAP id, such as ``1/1/c1/1:100``."""
    m = _PORT.fullmatch(text)
    assert m, f"unexpected port or SAP id: {text}"
    vlan = m["vlan"]
    return SrosBinding(port=m["port"], vlan=None if vlan is None else int(vlan))


def _parse_binding(text: str) -> SrosBinding:
    """Parse the Port/SapId column of ``show router interface``."""
    if text in ("system", "loopback"):
        return SrosBinding(loopback=True)
    # A routed VPLS interface, or one with neither a port nor `loopback`, which
    # SR OS keeps operationally down (batfish/batfish#10920).
    if text in ("rvpls", "n/a"):
        return SrosBinding()
    return _parse_port(text)


def parse_router_interface_rows_show(text: str) -> dict[str, SrosShowRow]:
    """Map each interface of ``show router interface`` to its row."""
    return {
        m["name"]: SrosShowRow(
            admin_up=m["admin"] == "Up", binding=_parse_binding(m["binding"])
        )
        for m in _ROW.finditer(text)
    }


def parse_ies_interfaces_show(text: str) -> Sequence[SrosInterface]:
    """Parse the IES interfaces out of ``show router interface``.

    IES interfaces are in the Base router, but ``info json /state router "Base"
    interface`` does not list them.
    """
    interfaces: list[SrosInterface] = []
    for m in _ROW.finditer(text):
        if m["mode"] != "IES":
            continue
        up = m["oper"] == "Up"
        prefix = m["prefix"]
        binding = _parse_binding(m["binding"])
        interfaces.append(
            SrosInterface(
                name=m["name"],
                oper_up=up,
                ipv4_up=up,
                primary_address=prefix.split("/")[0] if prefix else None,
                prefix=prefix,
                port=binding.port,
                vlan=binding.vlan,
                loopback=binding.loopback,
                admin_up=m["admin"] == "Up",
            )
        )
    return interfaces


def _parse_sap_binding(entry: dict) -> SrosBinding:
    """The binding in an interface state entry, from its ``sap`` list.

    Only a VPRN interface bound by a SAP has one. The state does not otherwise
    contain the binding.
    """
    if "sap" not in entry:
        return SrosBinding()
    (sap,) = entry["sap"]
    return _parse_port(sap["sap-id"])


def parse_interface_state_json(text: str) -> Sequence[SrosInterface]:
    """Parse ``info json /state ... interface`` into SrosInterfaces.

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
        binding = _parse_sap_binding(entry)
        interfaces.append(
            SrosInterface(
                name=entry["interface-name"],
                oper_up=entry["oper-state"] == "up",
                ipv4_up=ipv4.get("oper-state") == "up",
                primary_address=primary.get("oper-address"),
                if_index=entry.get("if-index"),
                mtu=entry.get("oper-ip-mtu"),
                port=binding.port,
                vlan=binding.vlan,
            )
        )
    return interfaces
