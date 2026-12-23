import logging
import re
from collections.abc import Sequence

from pyparsing import Group, OneOrMore, ParseResults

from ...common.exceptions import UnrecognizedLinesError
from ..grammar.interface import interface_block
from ..models.interfaces import FrrInterface

_state_code = ["up", "down"]


def parse_show_interface(text: str) -> Sequence[FrrInterface]:
    logger = logging.getLogger(__name__)
    # FRR knows only the name of a "pseudo interface": it has no state, MTU, or
    # speed to compare.
    text = "".join(
        block
        for block in re.split(r"(?m)^(?=Interface )", text)
        if not re.search(r"(?m)^\s*pseudo interface\s*$", block)
    )
    all_parse_results = OneOrMore(Group(interface_block())).scan_string(text)
    results: list[FrrInterface] = []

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


def construct_iface(record: ParseResults) -> FrrInterface:
    assert_list = ["name", "admin_state", "speed", "mtu"]
    assert all(item in record for item in assert_list)
    return FrrInterface(
        name=record["name"],
        admin=decide_iface_status(record["admin_state"]),
        line=decide_iface_status(record.get("line_state")),
        bandwidth=decide_iface_bandwidth(
            record["speed"], record.get("bandwidth"), record.get("bit_rate_unit")
        ),
        mtu=record["mtu"],
    )


def decide_iface_status(state: str | None) -> bool:
    if state is None or state == "down":
        return False
    else:
        return True


def decide_iface_bandwidth(
    speed: int, bandwidth: int | None, bit_rate_unit: str | None
) -> int:
    assert bit_rate_unit == "Mbps" or bit_rate_unit is None
    if bandwidth is None:
        return speed * 1000000
    else:
        # Whenever BW available in show output, FRR always assign it in `Mbps` unit only
        return bandwidth * 1000000
