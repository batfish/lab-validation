import json

from lab_validation.parsers.junos.commands.bgp_neighbors import (
    JunosBgpNeighbor,
    parse_show_bgp_neighbor_display_json,
)


def _peer(address: str, state: str, instance: str) -> dict:
    return {
        "peer-address": [{"data": address}],
        "peer-state": [{"data": state}],
        "peer-cfg-rti": [{"data": instance}],
    }


def test_parse_neighbors_of_instances() -> None:
    text = json.dumps(
        {
            "bgp-information": [
                {
                    "bgp-peer": [
                        _peer("10.0.0.1+179", "Established", "master"),
                        _peer("10.0.0.3", "Active", "VR1"),
                    ]
                }
            ]
        }
    )
    assert parse_show_bgp_neighbor_display_json(text + "\n{master:0}\n") == [
        JunosBgpNeighbor(vrf="default", peer_address="10.0.0.1", state="Established"),
        JunosBgpNeighbor(vrf="VR1", peer_address="10.0.0.3", state="Active"),
    ]


def test_parse_no_neighbors() -> None:
    text = '{"bgp-information": [{}]}'
    assert parse_show_bgp_neighbor_display_json(text) == []


def test_parse_bgp_not_running() -> None:
    text = '{"output": [{"data": "BGP is not running"}]}'
    assert parse_show_bgp_neighbor_display_json(text) == []
