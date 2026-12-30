from pathlib import Path

from lab_tests.tacacs import (
    device_tacacs_servers,
    parse_asa_tacacs_servers,
    parse_eos_tacacs_servers,
)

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


# Cisco ASAv 9.5(2)204, `show aaa-server`, with the per-server counters cut.
SHOW_AAA_SERVER = """Server Group:\t LOCAL
Server Protocol: Local database
Server Address:\t None
Server port:\t None
Server status:\t ACTIVE, Last transaction at 23:41:48 UTC Tue Dec 29 2026
Number of pending requests\t\t0

Server Group:\t TACACS+
Server Protocol: tacacs+
Server Address:\t 10.0.10.10
Server port:\t 49
Server status:\t ACTIVE, Last transaction at unknown
Number of pending requests\t\t0

Server Group:\t TACACS+
Server Protocol: tacacs+
Server Address:\t 10.0.10.11
Server port:\t 49
Server status:\t ACTIVE, Last transaction at unknown

Server Group:\t RAD
Server Protocol: radius
Server Address:\t 10.0.10.20
Server port:\t 1645(authentication), 1646(accounting)
Server status:\t ACTIVE, Last transaction at unknown
"""


def test_parse_asa_tacacs_servers_excludes_other_protocols():
    assert parse_asa_tacacs_servers(SHOW_AAA_SERVER) == {"10.0.10.10", "10.0.10.11"}


def test_parse_asa_tacacs_servers_none():
    assert parse_asa_tacacs_servers("") == set()


def test_device_tacacs_servers_asa(tmp_path: Path):
    (tmp_path / "show_aaa-server.txt").write_text(SHOW_AAA_SERVER)
    assert device_tacacs_servers(tmp_path) == {"10.0.10.10", "10.0.10.11"}
