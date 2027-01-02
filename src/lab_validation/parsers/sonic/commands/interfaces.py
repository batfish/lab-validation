import re
from collections.abc import Sequence

from ..models.interfaces import SonicInterfaceStatus, SonicIpInterface

_SPEED_UNITS = {"M": 1e6, "G": 1e9}


def parse_show_interfaces_status(text: str) -> Sequence[SonicInterfaceStatus]:
    """Parse SONiC 'show interfaces status'.

    Columns are located by header name. The trailing "Asym PFC" header is two
    words for one column, so it is the last header and never indexed.
    """
    lines = text.splitlines()
    header = lines[0].split()
    assert set(lines[1]) <= {"-", " "}, f"expected separator line, got {lines[1]!r}"
    col = {
        name: header.index(name)
        for name in ("Interface", "Speed", "MTU", "Oper", "Admin")
    }

    interfaces: list[SonicInterfaceStatus] = []
    for line in lines[2:]:
        fields = line.split()
        if not fields:
            continue
        interfaces.append(
            SonicInterfaceStatus(
                name=fields[col["Interface"]],
                speed=_parse_speed(fields[col["Speed"]]),
                mtu=int(fields[col["MTU"]]),
                oper_up=_parse_state(fields[col["Oper"]]),
                admin_up=_parse_state(fields[col["Admin"]]),
            )
        )
    return interfaces


def parse_show_ip_interfaces(text: str) -> Sequence[SonicIpInterface]:
    """Parse SONiC 'show ip interfaces'.

    Rows are cut at the column positions, as the 'Master' cell is blank for
    the default VRF. Columns are located by header name, as their order
    differs between versions. An interface with several addresses has one
    row for each, and the rows after the first have a blank 'Interface'.
    """
    lines = text.splitlines()
    assert set(lines[1]) <= {"-", " "}, f"expected separator line, got {lines[1]!r}"
    spans = [m.span() for m in re.finditer("-+", lines[1])]
    header = [lines[0][start:end].strip() for start, end in spans]
    col = {
        name: spans[header.index(name)]
        for name in ("Interface", "Master", "IPv4 address/mask")
    }

    interfaces: list[SonicIpInterface] = []
    for line in lines[2:]:
        if not line.strip():
            continue
        cells = {name: line[start:end].strip() for name, (start, end) in col.items()}
        prefix = cells["IPv4 address/mask"]
        if cells["Interface"]:
            interfaces.append(
                SonicIpInterface(
                    name=cells["Interface"],
                    vrf=cells["Master"] or "default",
                    prefixes=[prefix],
                )
            )
        else:
            interfaces[-1].prefixes.append(prefix)
    return interfaces


def _parse_speed(speed: str) -> float:
    """Convert a speed like '40G' or '100M' to bits per second."""
    return float(speed[:-1]) * _SPEED_UNITS[speed[-1]]


def _parse_state(state: str) -> bool:
    assert state in ("up", "down"), f"unexpected interface state {state!r}"
    return state == "up"
