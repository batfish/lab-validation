import json

import pytest

from lab_validation.parsers.arista.commands.bgp_neighbors import (
    AristaBgpNeighbor,
    parse_show_ip_bgp_neighbors_vrf_all_json,
)


def test_parse_neighbors_of_vrfs() -> None:
    text = json.dumps(
        {
            "vrfs": {
                "default": {
                    "peerList": [{"peerAddress": "10.0.0.1", "state": "Established"}]
                },
                "BLUE": {"peerList": [{"peerAddress": "10.0.0.3", "state": "Connect"}]},
            }
        }
    )
    assert parse_show_ip_bgp_neighbors_vrf_all_json(text) == [
        AristaBgpNeighbor(vrf="default", peer_address="10.0.0.1", state="Established"),
        AristaBgpNeighbor(vrf="BLUE", peer_address="10.0.0.3", state="Connect"),
    ]


def test_parse_bgp_inactive() -> None:
    text = '{"errors": ["BGP inactive"]}'
    assert parse_show_ip_bgp_neighbors_vrf_all_json(text) == []


def test_parse_unconverted_command() -> None:
    text = '{"errors": ["This is an unconverted command"]}'
    assert parse_show_ip_bgp_neighbors_vrf_all_json(text) is None


def test_parse_other_error() -> None:
    with pytest.raises(AssertionError):
        parse_show_ip_bgp_neighbors_vrf_all_json('{"errors": ["Invalid input"]}')
