import ipaddress
import re
from collections.abc import Sequence

from ..models.routes import FortiosBgpRoute, FortiosRoute

# Route codes in 'get router info routing-table all' to Batfish protocols.
_PROTOCOLS = {
    "K": "kernel",
    "C": "connected",
    "S": "static",
    "R": "rip",
    "B": "bgp",
    "O": "ospf",
    "O IA": "ospfIA",
    "O E1": "ospfE1",
    "O E2": "ospfE2",
    "O N1": "ospfN1",
    "O N2": "ospfN2",
}

_VRF_HEADER = re.compile(r"Routing table for VRF=(?:\S+\()?(\d+)\)?$")

# Codes, then the prefix. Codes are one letter, '*' for a candidate default,
# and an optional subtype (e.g. 'O E2').
_ROUTE = re.compile(
    r"(?P<code>[A-Z])\*?(?: (?P<subtype>[A-Z][A-Z0-9]?))?\s+"
    r"(?P<network>\d+\.\d+\.\d+\.\d+/\d+)\s+(?P<rest>.*)$"
)

# A further next hop of the previous route (ECMP).
_CONTINUATION = re.compile(r"\s+(?P<rest>\[\d+/\d+\].*)$")

_CONNECTED = re.compile(r"is directly connected, (?P<iface>[^,\s]+)(?:, .*)?$")

_DISTANCE = r"\[(?P<admin>\d+)/(?P<metric>\d+)\] "

_VIA = re.compile(
    _DISTANCE + r"via (?P<ip>\d+\.\d+\.\d+\.\d+)"
    r"(?:, (?P<iface>[^,\s]+)"
    r"| \(recursive (?:is directly connected, |via \S+, )(?P<rec_iface>[^)]+)\))"
    r"(?:, .*)?$"
)

# A route through an IPsec tunnel interface: the tunnel interface (its
# phase-1 name), then the tunnel's ID, which for a static tunnel is the
# peer's address (the phase-1 remote-gw).
_VIA_TUNNEL = re.compile(
    _DISTANCE + r"via (?P<tunnel>[^,\s]+) tunnel (?P<ip>\d+\.\d+\.\d+\.\d+)"
    r"(?:, .*)?$"
)

_DISTANCE_CONNECTED = re.compile(
    _DISTANCE + r"is directly connected, (?P<iface>[^,\s]+)(?:, .*)?$"
)

_SUMMARY = re.compile(_DISTANCE + r"is a summary, Null(?:, .*)?$")


def _parse_next_hop(vrf: str, network: str, protocol: str, rest: str) -> FortiosRoute:
    m = _CONNECTED.match(rest)
    if m:
        return FortiosRoute(
            vrf=vrf,
            network=network,
            protocol=protocol,
            admin=0,
            metric=0,
            next_hop_ip=None,
            next_hop_int=m.group("iface"),
        )
    m = _VIA.match(rest)
    if m:
        # A recursive next hop is resolved through another route, so the route
        # itself has only the IP.
        return FortiosRoute(
            vrf=vrf,
            network=network,
            protocol=protocol,
            admin=int(m.group("admin")),
            metric=int(m.group("metric")),
            next_hop_ip=m.group("ip"),
            next_hop_int=m.group("iface"),
        )
    m = _VIA_TUNNEL.match(rest)
    if m:
        return FortiosRoute(
            vrf=vrf,
            network=network,
            protocol=protocol,
            admin=int(m.group("admin")),
            metric=int(m.group("metric")),
            next_hop_ip=m.group("ip"),
            next_hop_int=m.group("tunnel"),
        )
    m = _DISTANCE_CONNECTED.match(rest)
    if m:
        return FortiosRoute(
            vrf=vrf,
            network=network,
            protocol=protocol,
            admin=int(m.group("admin")),
            metric=int(m.group("metric")),
            next_hop_ip=None,
            next_hop_int=m.group("iface"),
        )
    m = _SUMMARY.match(rest)
    if m:
        return FortiosRoute(
            vrf=vrf,
            network=network,
            protocol=protocol,
            admin=int(m.group("admin")),
            metric=int(m.group("metric")),
            next_hop_ip=None,
            next_hop_int=None,
            discard=True,
        )
    raise ValueError(f"Unrecognized next hop for {network}: {rest!r}")


def parse_get_router_info_routing_table_all(text: str) -> Sequence[FortiosRoute]:
    """Parses 'get router info routing-table all' into one route per next hop."""
    routes: list[FortiosRoute] = []
    vrf: str | None = None
    in_codes = False
    last: FortiosRoute | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("Codes:"):
            in_codes = True
            continue
        m = _VRF_HEADER.match(line)
        if m:
            vrf = m.group(1)
            in_codes = False
            last = None
            continue
        if in_codes:
            # Indented legend lines follow 'Codes:'.
            assert line.startswith(" "), line
            continue
        assert vrf is not None, line
        m = _ROUTE.match(line)
        if m:
            code = m.group("code")
            if m.group("subtype"):
                code += " " + m.group("subtype")
            last = _parse_next_hop(
                vrf, m.group("network"), _PROTOCOLS[code], m.group("rest")
            )
            routes.append(last)
            continue
        m = _CONTINUATION.match(line)
        if m and last is not None:
            routes.append(
                _parse_next_hop(vrf, last.network, last.protocol, m.group("rest"))
            )
            continue
        raise ValueError(f"Unrecognized line: {line!r}")
    return routes


_BGP_VRF_HEADER = re.compile(r"VRF \S+\((\d+)\) BGP table version")

_BGP_HEADER = (
    "    Network          Next Hop            Metric     LocPrf Weight RouteTag Path"
)

# Status codes, then network. The network has no length for a classful
# network.
_BGP_PATH = re.compile(r" (?P<status>[sdhS*> ]{2})(?P<internal>[i ])(?P<network>\S*)")

# Column offsets of the path fields. The header labels do not line up with
# the values: the metric is left-aligned and the rest are right-aligned.
_NEXT_HOP = slice(20, 37)
_METRIC = slice(37, 47)
_LOCPRF = slice(47, 54)
_WEIGHT = slice(54, 61)
_ROUTE_TAG = slice(61, 70)
_PATH = slice(70, None)


def _classful_network(network: str) -> str:
    """A network printed without a length has its classful length."""
    if "/" in network:
        return network
    first = int(network.split(".")[0])
    length = 8 if first < 128 else 16 if first < 192 else 24
    return str(ipaddress.ip_network(f"{network}/{length}"))


def _optional_int(text: str) -> int | None:
    return int(text) if text.strip() else None


def parse_get_router_info_bgp_network(text: str) -> Sequence[FortiosBgpRoute]:
    """Parses 'get router info bgp network' into one route per path."""
    routes: list[FortiosBgpRoute] = []
    vrf: str | None = None
    in_table = False
    network: str | None = None
    for line in text.splitlines():
        m = _BGP_VRF_HEADER.match(line)
        if m:
            vrf = m.group(1)
            continue
        if line.rstrip() == _BGP_HEADER:
            in_table = True
            continue
        if not in_table:
            continue
        if not line.strip():
            in_table = False
            continue
        m = _BGP_PATH.match(line)
        assert m is not None and "*" in m.group("status"), line
        # A path without a network is another path of the previous network.
        if m.group("network"):
            assert len(m.group("network")) < 16, f"network fills its column: {line}"
            network = _classful_network(m.group("network"))
        assert network is not None and vrf is not None, line
        path_tokens = line[_PATH].split()
        # The path ends with the origin code and a '<x/y>' field.
        assert path_tokens[-1].startswith("<"), line
        origin = path_tokens[-2]
        assert origin in ("i", "e", "?"), line
        weight = _optional_int(line[_WEIGHT])
        assert weight is not None, line
        routes.append(
            FortiosBgpRoute(
                vrf=vrf,
                network=network,
                best=">" in m.group("status"),
                internal=m.group("internal") == "i",
                next_hop_ip=line[_NEXT_HOP].strip(),
                metric=_optional_int(line[_METRIC]),
                local_preference=_optional_int(line[_LOCPRF]),
                weight=weight,
                as_path=tuple(int(a) for a in path_tokens[:-2]),
                origin=origin,
            )
        )
    return routes
