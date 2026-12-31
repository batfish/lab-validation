"""The communities EOS prints for a BGP or EVPN path, as Batfish writes them."""

import ipaddress
import re
from collections.abc import Iterable

from .asn import parse_asn

# The names EOS prints for well-known standard communities, and the numeric
# form in which Batfish writes them. EOS prints the others as numbers.
_WELL_KNOWN_COMMUNITIES = {
    "internet": "0:0",
    "GSHUT": "65535:0",
    "llgr-stale": "65535:6",
    "no-llgr": "65535:7",
    "no-export": "65535:65281",
    "no-advertise": "65535:65282",
    "local-as": "65535:65283",
}
_STANDARD_COMMUNITY = re.compile(r"\d+:\d+")

# EOS' prefix for a route target or a route origin (site of origin, `soo`),
# and the type and subtype Batfish writes it with: a 2-byte AS, an IPv4
# address, or a 4-byte AS.
_EXTENDED_COMMUNITY_TYPES = {
    "Route-Target-AS": 0x0002,
    "Route-Target-IP": 0x0102,
    "Route-Target-AS4": 0x0202,
    "Route-Origin-AS": 0x0003,
    "Route-Origin-IP": 0x0103,
    "Route-Origin-AS4": 0x0203,
}
# Extended communities that VXLAN adds to a route, which are not compared.
_IGNORED_EXTENDED_COMMUNITIES = ("TunnelEncap", "EvpnRouterMac")


def path_communities(
    standard: Iterable[str], extended: Iterable[str]
) -> frozenset[str]:
    """A path's standard communities, route targets, and route origins."""
    communities = {_standard_community(c) for c in standard}
    communities |= {
        _extended_community(c)
        for c in extended
        if c.partition(":")[0] not in _IGNORED_EXTENDED_COMMUNITIES
    }
    return frozenset(communities)


def _standard_community(c: str) -> str:
    if c in _WELL_KNOWN_COMMUNITIES:
        return _WELL_KNOWN_COMMUNITIES[c]
    if not _STANDARD_COMMUNITY.fullmatch(c):
        raise ValueError(f"Unrecognized community {c!r}")
    return c


def _extended_community(c: str) -> str:
    """Convert EOS' route target or route origin to Batfish's form.

    EOS prints ``Route-Target-<kind>:GA:LA`` or ``Route-Origin-<kind>:GA:LA``.

    Batfish writes ``(type << 8 | subtype):GA:LA``, with an IPv4 address as
    its 32-bit integer and an ``L`` after a global administrator that is not a
    2-byte AS. EOS prints a 4-byte AS in asdot when so configured.
    """
    kind, _, value = c.partition(":")
    if kind not in _EXTENDED_COMMUNITY_TYPES:
        raise ValueError(f"Unrecognized extended community {c!r}")
    ga, _, la = value.rpartition(":")
    if kind.endswith("-IP"):
        ga = f"{int(ipaddress.IPv4Address(ga))}L"
    elif kind.endswith("-AS4"):
        ga = f"{parse_asn(ga)}L"
    return f"{_EXTENDED_COMMUNITY_TYPES[kind]}:{ga}:{la}"
