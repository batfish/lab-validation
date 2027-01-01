import json

from lab_validation.parsers.junos.commands.ospf import (
    JunosOspfNeighbor,
    parse_show_ospf_neighbor_display_json,
)


def _neighbor(address: str, interface: str, state: str) -> dict:
    return {
        "neighbor-address": [{"data": address}],
        "interface-name": [{"data": interface}],
        "ospf-neighbor-state": [{"data": state}],
    }


def test_parse_neighbors() -> None:
    text = json.dumps(
        {
            "ospf-neighbor-information": [
                {
                    "ospf-neighbor": [
                        _neighbor("10.0.0.1", "ge-0/0/0.0", "Full"),
                        _neighbor("10.0.1.1", "ge-0/0/1.0", "2Way"),
                    ]
                }
            ]
        }
    )
    assert parse_show_ospf_neighbor_display_json(text + "\n{master:0}\n") == [
        JunosOspfNeighbor(address="10.0.0.1", interface="ge-0/0/0.0", state="Full"),
        JunosOspfNeighbor(address="10.0.1.1", interface="ge-0/0/1.0", state="2Way"),
    ]


def test_parse_no_neighbors() -> None:
    text = '{"ospf-neighbor-information": [{}]}'
    assert parse_show_ospf_neighbor_display_json(text) == []


def test_parse_ospf_not_running() -> None:
    text = '{"output": [{"data": "OSPF instance is not running"}]}'
    assert parse_show_ospf_neighbor_display_json(text) == []
