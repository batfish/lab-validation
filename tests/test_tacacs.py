from pathlib import Path

from lab_tests.tacacs import device_tacacs_servers, parse_eos_tacacs_servers

SHOW_TACACS = """{
    "tacacsServers": [
        {"serverInfo": {"hostname": "10.0.0.10", "authport": 49, "vrf": "TACVRF"}},
        {"serverInfo": {"hostname": "10.0.0.11", "authport": 49}}
    ],
    "groups": {
        "TAC": {
            "serverGroup": "TACACS+",
            "members": [
                {"hostname": "10.0.0.10", "authport": 49, "vrf": "TACVRF"},
                {"hostname": "10.0.0.12", "authport": 49, "vrf": "TACVRF"}
            ]
        }
    }
}
"""


def test_parse_eos_tacacs_servers_excludes_group_members():
    assert parse_eos_tacacs_servers(SHOW_TACACS) == {"10.0.0.10", "10.0.0.11"}


def test_parse_eos_tacacs_servers_none():
    assert parse_eos_tacacs_servers('{"tacacsServers": [], "groups": {}}') == set()


def test_device_tacacs_servers(tmp_path: Path):
    assert device_tacacs_servers(tmp_path) is None
    (tmp_path / "show_tacacs_|_json.txt").write_text(SHOW_TACACS)
    assert device_tacacs_servers(tmp_path) == {"10.0.0.10", "10.0.0.11"}
