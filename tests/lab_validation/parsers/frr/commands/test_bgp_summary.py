import json

from lab_validation.parsers.frr.commands.bgp_summary import (
    FrrBgpPeer,
    parse_show_bgp_vrf_all_summary_json,
)


def test_parse_peers_of_vrfs_and_address_families() -> None:
    text = json.dumps(
        {
            "default": {
                "ipv4Unicast": {"peers": {"10.0.0.1": {"state": "Established"}}},
                "l2VpnEvpn": {"peers": {"10.0.0.1": {"state": "Established"}}},
            },
            "BLUE": {"ipv4Unicast": {"peers": {"10.0.0.3": {"state": "Connect"}}}},
        }
    )
    assert parse_show_bgp_vrf_all_summary_json(text) == [
        FrrBgpPeer(vrf="default", peer="10.0.0.1", state="Established"),
        FrrBgpPeer(vrf="default", peer="10.0.0.1", state="Established"),
        FrrBgpPeer(vrf="BLUE", peer="10.0.0.3", state="Connect"),
    ]


def test_parse_no_bgp_instance() -> None:
    assert parse_show_bgp_vrf_all_summary_json("{\n}\n") == []
