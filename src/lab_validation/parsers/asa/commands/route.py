"""Parser for ASA's "show route"."""

import ipaddress
import re
from collections.abc import Sequence

from ...common.exceptions import UnrecognizedLinesError
from ...ios.commands.route import parse_show_ip_route
from ...ios.models.routes import IosIpRoute

_ADDRESS = r"\d+\.\d+\.\d+\.\d+"
_ADDRESS_AND_MASK = re.compile(rf"({_ADDRESS}) ({_ADDRESS})")
_TABLE = re.compile(r"\s*Codes: .*?\nGateway of last resort is [^\n]*\n", re.DOTALL)


def parse_show_route(output: str) -> Sequence[IosIpRoute]:
    """Parses ASA's "show route".

    The output is that of IOS's "show ip route", except that a network is
    written as an address and a mask.
    """
    table = _TABLE.match(output)
    if not table:
        raise UnrecognizedLinesError(f"Not a routing table:\n{output}")
    route_lines = [line for line in output[table.end() :].splitlines() if line.strip()]
    routes = parse_show_ip_route(_ADDRESS_AND_MASK.sub(_to_prefix, output))
    # The IOS parser skips some text it does not match. Each line of an ASA's
    # table is one route.
    if len(routes) != len(route_lines):
        raise UnrecognizedLinesError(
            f"Parsed {len(routes)} routes from {len(route_lines)} lines:\n"
            + "\n".join(route_lines)
        )
    return routes


def _to_prefix(match: re.Match[str]) -> str:
    return ipaddress.ip_network(f"{match[1]}/{match[2]}").with_prefixlen
