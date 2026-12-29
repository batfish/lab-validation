import json
from collections.abc import Mapping

import attr

from .utils import remove_unused_lines


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class JunosIsisInterfaceLevel:
    """One level of one interface in `show isis interface detail`.

    ``hello_interval`` and ``hold_time`` are in seconds; the device prints
    neither for a passive level. ``dis`` is True when the device is the
    designated IS on the interface at this level, False when another
    router is, and None when it reports no DIS (a point-to-point or passive
    interface, or a LAN with no adjacency).
    """

    interface: str
    level: int
    passive: bool
    hello_interval: float | None
    hold_time: int | None
    dis: bool | None


def _data(entry: Mapping, key: str) -> str | None:
    """The value of an optional field: absent, for one, on a passive level."""
    if key not in entry:
        return None
    return str(entry[key][0]["data"])


def parse_show_isis_interface_detail_json(
    text: str,
) -> Mapping[tuple[str, int], JunosIsisInterfaceLevel]:
    """Map (interface, level) to what `show isis interface detail | display json`
    reports for it. Output that is not JSON (a device that runs no IS-IS)
    yields an empty mapping."""
    try:
        json_obj = json.loads(remove_unused_lines(text))
    except ValueError:
        return {}
    levels: dict[tuple[str, int], JunosIsisInterfaceLevel] = {}
    for info in json_obj.get("isis-interface-information", []):
        for iface in info.get("isis-interface", []):
            name = str(iface["interface-name"][0]["data"])
            for level_data in iface["interface-level-data"]:
                level = int(level_data["level"][0]["data"])
                hello = _data(level_data, "hello-time")
                hold = _data(level_data, "holdtime")
                dis_flag = _data(level_data, "dr-flag")
                levels[(name, level)] = JunosIsisInterfaceLevel(
                    interface=name,
                    level=level,
                    passive="passive" in level_data,
                    hello_interval=None if hello is None else float(hello),
                    hold_time=None if hold is None else int(hold),
                    dis=None if dis_flag is None else dis_flag == "us",
                )
    return levels
