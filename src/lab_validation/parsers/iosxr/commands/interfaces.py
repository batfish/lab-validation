import logging

from pyparsing import (
    Group,
    Literal,
    MatchFirst,
    OneOrMore,
    Optional as ParsingOptional,
    ParserElement,
    ParseResults,
    SkipTo,
    Word,
    printables,
    stringEnd,
)

from ...common.exceptions import UnrecognizedLinesError
from ...common.tokens import dec, prefix, to_eol
from ...common.utils import convert_cisco_intf_name
from ..models.interfaces import IosXrInterface

_state = MatchFirst([Literal("up"), Literal("down")])


def _get_iface_line() -> ParserElement:
    return (
        Word(printables).set_results_name("name")
        + "is"
        + ParsingOptional(Literal("administratively")).set_results_name(
            "administratively"
        )
        + _state.set_results_name("admin_state")
        + ", line protocol is"
        + ParsingOptional("administratively")
        + _state.set_results_name("line_protocol")
        + to_eol
    )


def _get_mtu_bw_line() -> ParserElement:
    return (
        "MTU"
        + dec.set_results_name("mtu")
        + "bytes,"
        + "BW"
        + dec.set_results_name("bw")
        + "Kbit"
        + to_eol
    )


def _get_addr_line() -> ParserElement:
    return "Internet address is" + prefix.set_results_name("prefix")


def _interface_block() -> ParserElement:
    iface_line = _get_iface_line()
    return (
        iface_line
        + "Interface state"
        + to_eol
        + ParsingOptional(_dampening())
        + "Hardware is"
        + to_eol
        + ParsingOptional("Description" + to_eol)
        + ParsingOptional(_get_addr_line())
        + SkipTo("MTU")
        + _get_mtu_bw_line()
        + SkipTo(MatchFirst([iface_line, stringEnd]))
    )


def _dampening() -> ParserElement:
    return (
        "Dampening enabled"
        + to_eol
        + "half-life"
        + to_eol
        + "suppress"
        + to_eol
        + "restart-penalty"
        + to_eol
    )


def parse_show_interfaces(text: str) -> list[IosXrInterface]:
    all_parse_results = OneOrMore(Group(_interface_block())).scan_string(text)
    results: list[IosXrInterface] = []

    logger = logging.getLogger(__name__)
    last_loc = 0
    for records, start_loc, end_loc in all_parse_results:
        for record in records:
            results.append(construct_iface(record))
        if start_loc != last_loc and last_loc != 0:
            raise UnrecognizedLinesError(f"Did not match:\n{text[last_loc:start_loc]}")
        last_loc = end_loc
    if not results:
        logger.warning("No interface data found")
    return results


def construct_iface(record: ParseResults) -> IosXrInterface:
    assert_list = ["name", "line_protocol", "admin_state"]
    assert all(item in record for item in assert_list)
    return IosXrInterface(
        name=convert_cisco_intf_name(record["name"]),
        line_protocol=record["line_protocol"],
        admin_state=record["admin_state"],
        admin_up="administratively" not in record,
        prefix=record.get("prefix"),
        mtu=record.get("mtu"),
        bw=record.get("bw"),
    )
