import json

from lab_validation.parsers.junos.commands.isis import (
    JunosIsisInterfaceLevel,
    parse_show_isis_interface_detail_json,
)


def _d(value: str) -> list[dict[str, str]]:
    return [{"data": value}]


def _iface(name: str, **level: str) -> dict:
    level_data = {"level": _d("2"), "adjacency-count": _d("1")}
    level_data.update({k.replace("_", "-"): _d(v) for k, v in level.items()})
    return {"interface-name": _d(name), "interface-level-data": [level_data]}


def _output(*ifaces: dict) -> str:
    return json.dumps(
        {"isis-interface-information": [{"isis-interface": list(ifaces)}]}
    )


def test_parse_p2p_dis_non_dis_and_passive() -> None:
    text = _output(
        _iface("ge-0/0/0.0", hello_time="9.000", holdtime="27"),
        _iface(
            "ge-0/0/1.0",
            hello_time="3.000",
            holdtime="9",
            dr_id_two="r1.02",
            dr_flag="us",
        ),
        _iface(
            "ge-0/0/2.0",
            hello_time="9.000",
            holdtime="27",
            dr_id_two="r1.02",
            dr_flag="not us",
        ),
        _iface("lo0.0", passive="Passive"),
    )
    assert parse_show_isis_interface_detail_json(text) == {
        ("ge-0/0/0.0", 2): JunosIsisInterfaceLevel(
            interface="ge-0/0/0.0",
            level=2,
            passive=False,
            hello_interval=9.0,
            hold_time=27,
            dis=None,
        ),
        ("ge-0/0/1.0", 2): JunosIsisInterfaceLevel(
            interface="ge-0/0/1.0",
            level=2,
            passive=False,
            hello_interval=3.0,
            hold_time=9,
            dis=True,
        ),
        ("ge-0/0/2.0", 2): JunosIsisInterfaceLevel(
            interface="ge-0/0/2.0",
            level=2,
            passive=False,
            hello_interval=9.0,
            hold_time=27,
            dis=False,
        ),
        ("lo0.0", 2): JunosIsisInterfaceLevel(
            interface="lo0.0",
            level=2,
            passive=True,
            hello_interval=None,
            hold_time=None,
            dis=None,
        ),
    }


def test_parse_master_suffix() -> None:
    text = _output(_iface("ge-0/0/0.0", hello_time="9.000", holdtime="27"))
    assert set(parse_show_isis_interface_detail_json(text + "\n{master:0}\n")) == {
        ("ge-0/0/0.0", 2)
    }


def test_parse_not_json() -> None:
    assert parse_show_isis_interface_detail_json("error: IS-IS not running") == {}
