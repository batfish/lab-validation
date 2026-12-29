import json
from collections.abc import Mapping, Sequence

import attr

from .utils import remove_unused_lines


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosAppliedFilter:
    """One firewall filter a logical interface applies, from
    `show interfaces filters | display json`.

    ``family`` is the protocol family it is applied under (``inet``,
    ``inet6``, ...) and ``direction`` the field the device prints it in,
    e.g. ``filter-input`` or ``filter-output``.
    """

    interface: str
    family: str
    direction: str
    name: str


def _data(entry: Mapping, key: str) -> str:
    return str(entry[key][0]["data"])


def parse_show_interfaces_filters_json(text: str) -> Sequence[JunosAppliedFilter]:
    """Every filter the device reports applied to a logical interface."""
    json_obj = json.loads(remove_unused_lines(text))
    applied: list[JunosAppliedFilter] = []
    for info in json_obj["interface-filter-information"]:
        for phys in info["physical-interface"]:
            # A physical interface with no units has no logical-interface.
            for logical in phys.get("logical-interface", []):
                ifname = _data(logical, "name")
                # A unit with no protocol family has no filter-information.
                for fam in logical.get("filter-information", []):
                    # The device prints an empty object first.
                    if "filter-family" not in fam:
                        continue
                    family = _data(fam, "filter-family")
                    for key in fam:
                        if key == "filter-family" or not key.startswith("filter-"):
                            continue
                        for entry in fam[key]:
                            applied.append(
                                JunosAppliedFilter(
                                    interface=ifname,
                                    family=family,
                                    direction=key,
                                    name=str(entry["data"]),
                                )
                            )
    return applied
