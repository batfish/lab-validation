import json
from pathlib import Path

import pytest

from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.FrrValidator import FrrValidator


def test_host_only_interfaces_are_not_compared(tmp_path: Path) -> None:
    """The management port and pimd's register interfaces are not configured."""
    blocks = [
        f"Interface {name} is up, line protocol is up\n"
        "  index 1 metric 0 mtu 1500 speed 0 txqlen 0\n"
        for name in ("eth0", "pimreg", "pim6reg")
    ]
    (tmp_path / FrrValidator.SHOW_INTERFACES_FILENAME_TXT).write_text("".join(blocks))

    assert FrrValidator(tmp_path).validate_interface_properties([], set()) == {}


def test_bgp_sessions_are_compared(tmp_path: Path) -> None:
    peers = {
        "10.0.0.1": {"state": "Established"},
        "10.0.0.2": {"state": "Connect"},
    }
    (tmp_path / FrrValidator.SHOW_BGP_SUMMARY_FILENAME_TXT).write_text(
        json.dumps({"default": {"ipv4Unicast": {"peers": peers}}})
    )
    batfish = [
        BgpSessionState(vrf="default", remote_ip="10.0.0.1", established=True),
        BgpSessionState(vrf="default", remote_ip="10.0.0.2", established=True),
    ]

    assert FrrValidator(tmp_path).validate_bgp_sessions(batfish) == {
        "BGP session in VRF default to 10.0.0.2": (
            "device: not established, Batfish: established"
        )
    }


@pytest.mark.parametrize("output", [None, "bgpd is not running\n"])
def test_bgp_sessions_unknown_without_bgpd(tmp_path: Path, output: str | None) -> None:
    if output is not None:
        (tmp_path / FrrValidator.SHOW_BGP_SUMMARY_FILENAME_TXT).write_text(output)

    assert FrrValidator(tmp_path).validate_bgp_sessions([]) is None
