"""Parser for the detail form of IOS-XE BGP output.

Reads "show ip bgp all detail" and the one-prefix commands, such as
"show ip bgp <prefix>". An entry is a prefix and its paths. A path is its AS
path, indented two spaces, then its next hop, indented four, then its
attributes, indented six.
"""

import re
from collections.abc import Sequence

from ..models.bgp import IosBgpPathDetail

# Other address families print their entries differently.
_PARSED_ADDRESS_FAMILIES = (None, "IPv4 Unicast", "VPNv4 Unicast")

_ADDRESS_FAMILY = re.compile(r"For address family: (.+?)\s*$")
_ROUTE_DISTINGUISHER = re.compile(
    r"Route Distinguisher: \S+(?: \(default for vrf ([^)]+)\))?"
)
_ENTRY = re.compile(r"BGP routing table entry for (\S+?),")
# "show ip bgp all detail" indents this line, and "show ip bgp <prefix>" does not.
_PATH_COUNT = re.compile(r"(?:  )?Paths: \((\d+) available")
_NEXT_HOP = re.compile(r"    (\S+).* from (\S+) \(([^)]+)\)")
_ORIGINATOR = re.compile(r"      Originator: ([^,\s]+)")


def parse_show_bgp_detail(output: str) -> Sequence[IosBgpPathDetail]:
    """Returns every IPv4 and VPNv4 unicast path, as the device prints it.

    Output for one prefix has no address family line, and its paths are
    returned whatever their family. Output with no entry, such as
    "% Network not in table", has no paths.
    """
    paths: list[IosBgpPathDetail] = []
    address_family: str | None = None
    vrf = "default"
    prefix: str | None = None
    entry: list[str] = []

    def end_entry() -> None:
        if prefix is not None:
            paths.extend(_parse_entry(address_family, vrf, prefix, entry))

    for line in output.splitlines():
        family = _ADDRESS_FAMILY.match(line)
        distinguisher = _ROUTE_DISTINGUISHER.match(line)
        start = _ENTRY.match(line)
        if not (family or distinguisher or start):
            entry.append(line)
            continue
        end_entry()
        prefix, entry = None, []
        if family:
            address_family, vrf = family[1], "default"
        elif distinguisher:
            vrf = distinguisher[1] or "default"
        elif start and address_family in _PARSED_ADDRESS_FAMILIES:
            prefix = start[1]
    end_entry()
    return paths


def _parse_entry(
    address_family: str | None, vrf: str, prefix: str, lines: Sequence[str]
) -> list[IosBgpPathDetail]:
    starts = [
        i
        for i in range(len(lines) - 1)
        if re.match(r"  \S", lines[i]) and _NEXT_HOP.match(lines[i + 1])
    ]
    count = next((m for line in lines if (m := _PATH_COUNT.match(line))), None)
    if count is None:
        raise ValueError(f"{prefix}: no Paths line")
    if int(count[1]) != len(starts):
        raise ValueError(f"{prefix}: {count[1]} paths available, read {len(starts)}")
    return [
        _parse_path(address_family, vrf, prefix, lines[start:end])
        for start, end in zip(starts, starts[1:] + [len(lines)])
    ]


def _parse_path(
    address_family: str | None, vrf: str, prefix: str, lines: Sequence[str]
) -> IosBgpPathDetail:
    # "65001, (received & used)": annotations follow the first ", ".
    as_path, *annotations = lines[0].strip().split(", ")
    next_hop = _NEXT_HOP.match(lines[1])
    assert next_hop is not None
    origin_line = next(x.strip() for x in lines if x.startswith("      Origin "))
    attributes = origin_line.split(", ")
    values = dict(a.split(" ", 1) for a in attributes if " " in a)

    communities: list[str] = []
    in_community = False
    originator = None
    for line in lines:
        if line.startswith("      Community: "):
            communities = line.split()[1:]
            in_community = True
        elif in_community and line.startswith("        "):
            communities += line.split()
        else:
            in_community = False
        if match := _ORIGINATOR.match(line):
            originator = match[1]

    return IosBgpPathDetail(
        address_family=address_family,
        vrf=vrf,
        prefix=prefix,
        as_path="" if as_path == "Local" else as_path,
        imported=any(a.startswith("imported path from ") for a in annotations),
        next_hop=next_hop[1],
        peer=next_hop[2],
        router_id=next_hop[3],
        originator=originator,
        origin=values["Origin"].lower(),
        metric=_optional_int(values.get("metric")),
        local_preference=_optional_int(values.get("localpref")),
        weight=_optional_int(values.get("weight")),
        communities=tuple(communities),
        best="best" in attributes,
        # IOS may qualify it, as in "multipath(oldest)".
        multipath=any(a.startswith("multipath") for a in attributes),
    )


def _optional_int(value: str | None) -> int | None:
    return None if value is None else int(value)
