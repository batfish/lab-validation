import json

import pytest

from lab_validation.parsers.arista.commands.ospf import (
    AristaOspfNeighbor,
    parse_show_ip_ospf_neighbor_json,
)


def _neighbor(address: str, interface: str, state: str) -> dict[str, object]:
    return {
        "routerId": "192.0.2.1",
        "interfaceAddress": address,
        "interfaceName": interface,
        "adjacencyState": state,
    }


def test_parse_every_vrf_and_instance() -> None:
    text = json.dumps(
        {
            "vrfs": {
                "default": {
                    "instList": {
                        "1": {
                            "ospfNeighborEntries": [
                                _neighbor("10.0.0.1", "Ethernet1", "full")
                            ]
                        },
                        "2": {"ospfNeighborEntries": []},
                    }
                },
                "VR": {
                    "instList": {
                        "3": {
                            "ospfNeighborEntries": [
                                _neighbor("10.0.1.1", "Vlan10", "2Ways")
                            ]
                        }
                    }
                },
            }
        }
    )

    assert parse_show_ip_ospf_neighbor_json(text) == [
        AristaOspfNeighbor(address="10.0.0.1", interface="Ethernet1", state="full"),
        AristaOspfNeighbor(address="10.0.1.1", interface="Vlan10", state="2Ways"),
    ]


def test_parse_no_ospf() -> None:
    assert parse_show_ip_ospf_neighbor_json('{"vrfs": {}}') == []


def test_parse_unexpected_shape() -> None:
    with pytest.raises(KeyError):
        parse_show_ip_ospf_neighbor_json("{}")
