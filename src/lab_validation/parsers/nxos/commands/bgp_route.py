import re
from collections.abc import Sequence

from pyparsing import (
    Combine,
    Group,
    Literal,
    MatchFirst,
    OneOrMore,
    Optional,
    ParserElement,
    Regex,
    SkipTo,
    White,
    Word,
    ZeroOrMore,
    alphanums,
    one_of,
    stringEnd,
)

from lab_validation.parsers.common.exceptions import UnrecognizedLinesError
from lab_validation.parsers.common.tokens import dec, ip, newline, prefix
from lab_validation.parsers.nxos.models.routes import NxosBgpRoute

_IPv4_PATTERN = re.compile(r"\d+\.\d+\.\d+\.\d+")


def parse_show_ip_bgp_all(text: str) -> Sequence[NxosBgpRoute]:
    all_parse_results = OneOrMore(_vrf_af_routes()).parse_string(text)
    routes: list[NxosBgpRoute] = []
    network = ""
    for table in all_parse_results:
        vrf = table["vrf"]
        af = table["af"]
        assert af == "IPv4 Unicast"  # TODO: handle more
        for record in table.get("routes", []):
            # network `None` means the least-cost(not valid best) route; hence will use network from previous record
            if record.get("network") is not None:
                network = record["network"]
            as_path = _get_as_path(_filter_empty(record.get("as_path", "")))
            routes.append(
                NxosBgpRoute(
                    network=network,
                    protocol=_get_protocol(record["path_type"]),
                    next_hop_ip=record["next_hop"],
                    metric=record.get("metric", 0),
                    vrf=vrf,
                    as_path=as_path,
                    best_path=record["status"][1] in (">", "|"),
                    local_preference=record.get("local_preference", 100),
                    origin_type=record["origin_type"],
                    weight=record["weight"],
                )
            )
        if "padding" in table and _IPv4_PATTERN.search(table.padding):
            # An IP address appears in the padding, likely indicating a parsing problem
            raise UnrecognizedLinesError(
                "Unexpected IP address in what is being parsed as padding: "
                + table.padding
            )
    return routes


def _af_name() -> ParserElement:
    """A valid BGP address family"""
    return (
        # TODO: there are more
        Literal("IPv4 Unicast")
    )


def _vrf_af_header() -> ParserElement:
    """The header for a BGP table for one VRF, one AF."""
    return (
        Literal("BGP routing table information for VRF ").suppress()
        + Word(alphanums + "-_").set_results_name("vrf")
        + Literal(", address family ").suppress()
        + _af_name().set_results_name("af")
    )


def _af_table_routes_header() -> ParserElement:
    return (
        Literal("Network")
        + Literal("Next Hop")
        + Literal("Metric")
        + Literal("LocPrf")
        + Literal("Weight")
        + Literal("Path")
        + newline
    ).suppress()


def _vrf_af_routes() -> ParserElement:
    return Group(
        _vrf_af_header()
        + SkipTo(_af_table_routes_header())
        + _af_table_routes_header().suppress()
        + OneOrMore(_get_record()).set_results_name("routes")
        # Next VRF or EOF. Save the skipped text as padding.
        + SkipTo(MatchFirst([_vrf_af_header(), stringEnd])).set_results_name("padding")
    )


def _get_record() -> ParserElement:
    route_status = Combine(
        one_of(["*", "s", " "]) + one_of([">", "|", " "])
    ).set_results_name("status")
    path_type = MatchFirst(
        [
            Literal("e"),
            Literal("l"),
            Literal("i"),
            Literal("a"),
            Literal("r"),
            Literal("c"),
        ]
    )
    origin_type = Regex(r"(e|i|\?)")
    # Confederation segments are parenthesized, e.g. "(65001 65002) 7".
    as_path = ZeroOrMore(Regex(r"\(?\d+\)?") + White(" ")).set_results_name("as_path")
    record = Group(
        route_status
        + Optional(White(" ", max=1))
        + path_type.set_results_name("path_type")
        + Optional(prefix.set_results_name("network"))
        + White(" ", min=1)
        + ip.set_results_name("next_hop")
        + White(" ", min=1, max=18)
        + Optional(dec).set_results_name("metric")
        + White(" ", min=1, max=9)
        + Optional(dec).set_results_name("local_preference")
        + White(" ", min=1)
        + dec.set_results_name("weight")
        + White(" ", min=1)
        + as_path
        + origin_type.set_results_name("origin_type")
        + Optional(newline)
    ).leave_whitespace()
    return record


def _get_protocol(path_type: str) -> str:
    if path_type == "i":
        return "ibgp"
    if path_type == "a":
        return "bgp_aggregate"
    return "bgp"


def _get_as_path(tokens: Sequence[str]) -> tuple[int | tuple[int, ...], ...]:
    """Convert AS path tokens such as ["(65001", "65002)", "7"] to an AS path.

    Each AS in a confederation segment becomes its own one-element tuple,
    matching how Batfish renders one confederation AS set per hop.
    """
    as_path: list[int | tuple[int, ...]] = []
    in_confed = False
    for token in tokens:
        if token.startswith("("):
            assert not in_confed, tokens
            in_confed = True
            token = token[1:]
        closes = token.endswith(")")
        if closes:
            assert in_confed, tokens
            token = token[:-1]
        as_path.append((int(token),) if in_confed else int(token))
        if closes:
            in_confed = False
    assert not in_confed, tokens
    return tuple(as_path)


def _filter_empty(as_path_list: Sequence[str]) -> list[str]:
    return list(filter(lambda x: (False if x == " " else True), as_path_list))
