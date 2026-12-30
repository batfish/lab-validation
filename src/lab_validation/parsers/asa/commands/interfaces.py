"""Parser for ASA's "show interface"."""

import ipaddress
import re
from collections.abc import Sequence

from ...common.exceptions import UnrecognizedLinesError
from ..models.interfaces import AsaInterface

_HEADER = re.compile(
    r'Interface (?P<hardware_name>\S+) "(?P<nameif>[^"]*)", '
    r"is (?:up|down|administratively down), "
    r"line protocol is (?P<protocol>up|down)"
)
_BANDWIDTH = re.compile(r"  Hardware is .+, BW (?P<mbps>\d+) Mbps, DLY \d+ usec")
_ADDRESS = re.compile(
    r"\s+IP address (?:unassigned|(?P<ip>[\d.]+), subnet mask (?P<mask>[\d.]+))"
)


def parse_show_interface(output: str) -> Sequence[AsaInterface]:
    """Parses ASA's "show interface".

    Each interface is a header line followed by indented lines, of which the
    bandwidth and the address are read.
    """
    blocks: list[tuple[re.Match[str], list[str]]] = []
    for line in output.splitlines():
        header = _HEADER.fullmatch(line)
        if header:
            blocks.append((header, []))
        elif blocks and (not line or line[0].isspace()):
            blocks[-1][1].append(line)
        else:
            raise UnrecognizedLinesError(f"Unrecognized line: {line!r}")
    if not blocks:
        raise UnrecognizedLinesError("No interfaces in show interface output")
    return [_parse_interface(header, body) for header, body in blocks]


def _parse_interface(header: re.Match[str], body: list[str]) -> AsaInterface:
    bandwidth = _only_match(_BANDWIDTH, header, body)
    address = _only_match(_ADDRESS, header, body)
    prefix = None
    if address["ip"] is not None:
        prefix = ipaddress.ip_interface(
            f"{address['ip']}/{address['mask']}"
        ).with_prefixlen
    return AsaInterface(
        hardware_name=header["hardware_name"],
        nameif=header["nameif"],
        line_up=header["protocol"] == "up",
        bandwidth=int(bandwidth["mbps"]) * 1_000_000,
        prefix=prefix,
    )


def _only_match(
    pattern: re.Pattern[str], header: re.Match[str], body: list[str]
) -> re.Match[str]:
    """The match of the one line of an interface that the pattern matches."""
    matches = [m for m in map(pattern.fullmatch, body) if m]
    if len(matches) != 1:
        raise UnrecognizedLinesError(
            f"Expected one line matching {pattern.pattern!r} under {header[0]!r}, "
            f"found {len(matches)}:\n" + "\n".join(body)
        )
    return matches[0]
