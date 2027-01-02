import json
from pathlib import Path

import pytest

from lab_validation.validators.AristaValidator import AristaValidator
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.IosValidator import IosValidator
from lab_validation.validators.IosXrValidator import IosXrValidator
from lab_validation.validators.JunosValidator import JunosValidator
from lab_validation.validators.utils.bgp_sessions import compare_bgp_sessions
from lab_validation.validators.vendor_validator import VendorValidator


def _session(peer: str, established: bool, vrf: str = "default") -> BgpSessionState:
    return BgpSessionState(vrf=vrf, remote_ip=peer, established=established)


def test_sessions_that_agree_pass() -> None:
    device = [_session("10.0.0.1", True), _session("10.0.0.3", False)]
    batfish = [_session("10.0.0.1", True), _session("10.0.0.3", False)]
    assert compare_bgp_sessions(device, batfish) == {}


def test_session_down_on_both_sides_passes_when_one_side_lacks_it() -> None:
    assert compare_bgp_sessions([_session("10.0.0.1", False)], []) == {}
    assert compare_bgp_sessions([], [_session("10.0.0.1", False)]) == {}


@pytest.mark.parametrize(
    "device,batfish,expected",
    [
        (True, False, "device: established, Batfish: not established"),
        (False, True, "device: not established, Batfish: established"),
        (True, None, "device: established, Batfish: no session"),
        (None, True, "device: no session, Batfish: established"),
    ],
)
def test_session_established_on_one_side_fails(
    device: bool | None, batfish: bool | None, expected: str
) -> None:
    device_sessions = [] if device is None else [_session("10.0.0.1", device, "v")]
    batfish_sessions = [] if batfish is None else [_session("10.0.0.1", batfish, "v")]
    assert compare_bgp_sessions(device_sessions, batfish_sessions) == {
        "BGP session in VRF v to 10.0.0.1": expected
    }


def test_sessions_are_matched_by_vrf() -> None:
    failures = compare_bgp_sessions(
        [_session("10.0.0.1", True, "a")], [_session("10.0.0.1", True, "b")]
    )
    assert list(failures) == [
        "BGP session in VRF a to 10.0.0.1",
        "BGP session in VRF b to 10.0.0.1",
    ]


def test_any_established_listing_establishes_the_session() -> None:
    device = [_session("10.0.0.1", False), _session("10.0.0.1", True)]
    assert compare_bgp_sessions(device, [_session("10.0.0.1", True)]) == {}


def test_ipv6_peers_and_listen_ranges_are_left_out() -> None:
    device = [_session("2001:db8::1", True), _session("fe80::1%Et1", True)]
    batfish = [_session("10.0.0.0/24", False), _session("2001:db8::2", True)]
    assert compare_bgp_sessions(device, batfish) == {}


@pytest.mark.parametrize(
    "validator,filename,output",
    [
        (
            IosValidator,
            "show_ip_bgp_all_neighbor.txt",
            "BGP neighbor is 10.0.0.1,  remote AS 2, external link\n"
            "  BGP state = Established, up for 00:00:01\n",
        ),
        (
            AristaValidator,
            "show_ip_bgp_neighbors_vrf_all_|_json.json",
            json.dumps(
                {
                    "vrfs": {
                        "default": {
                            "peerList": [
                                {"peerAddress": "10.0.0.1", "state": "Established"}
                            ]
                        }
                    }
                }
            ),
        ),
        (
            IosXrValidator,
            "show_bgp_all_all_neighbors.txt",
            "BGP neighbor is 10.0.0.1\n"
            " Remote AS 2, local AS 1, external link\n"
            "  BGP state = Established, up for 00:00:01\n",
        ),
        (
            JunosValidator,
            "show_bgp_neighbor_|_display_json.txt",
            json.dumps(
                {
                    "bgp-information": [
                        {
                            "bgp-peer": [
                                {
                                    "peer-address": [{"data": "10.0.0.1+179"}],
                                    "peer-state": [{"data": "Established"}],
                                    "peer-cfg-rti": [{"data": "master"}],
                                }
                            ]
                        }
                    ]
                }
            ),
        ),
    ],
)
def test_validators(
    tmp_path: Path, validator: type[VendorValidator], filename: str, output: str
) -> None:
    device = validator(tmp_path)  # type: ignore[call-arg]
    assert device.validate_bgp_sessions([]) is None
    (tmp_path / filename).write_text(output)
    assert device.validate_bgp_sessions([_session("10.0.0.1", True)]) == {}
    assert device.validate_bgp_sessions([]) == {
        "BGP session in VRF default to 10.0.0.1": (
            "device: established, Batfish: no session"
        )
    }


def test_arista_unconverted_command_is_not_compared(tmp_path: Path) -> None:
    (tmp_path / "show_ip_bgp_neighbors_vrf_all_|_json.txt").write_text(
        '{"errors": ["This is an unconverted command"]}'
    )
    assert AristaValidator(tmp_path).validate_bgp_sessions([]) is None


def _xr_neighbor(peer: str, state: str, vrf: str | None = None) -> str:
    suffix = "" if vrf is None else f", vrf {vrf}"
    return f"BGP neighbor is {peer}{suffix}\n  BGP state = {state}\n"


def test_iosxr_compares_the_sessions_of_vrfs(tmp_path: Path) -> None:
    (tmp_path / "show_bgp_all_all_neighbors.txt").write_text(
        _xr_neighbor("10.0.0.1", "Established")
    )
    (tmp_path / "show_bgp_vrf_all_neighbors.txt").write_text(
        _xr_neighbor("10.0.0.3", "Established", "red")
        + _xr_neighbor("10.0.0.5", "Active", "blue")
    )
    batfish = [
        _session("10.0.0.1", True),
        _session("10.0.0.3", False, "red"),
        _session("10.0.0.5", True, "blue"),
    ]
    assert IosXrValidator(tmp_path).validate_bgp_sessions(batfish) == {
        "BGP session in VRF blue to 10.0.0.5": (
            "device: not established, Batfish: established"
        ),
        "BGP session in VRF red to 10.0.0.3": (
            "device: established, Batfish: not established"
        ),
    }


def test_iosxr_leaves_out_vrfs_whose_neighbors_were_not_collected(
    tmp_path: Path,
) -> None:
    (tmp_path / "show_bgp_all_all_neighbors.txt").write_text("")
    batfish = [_session("10.0.0.1", True, "red")]
    assert IosXrValidator(tmp_path).validate_bgp_sessions(batfish) == {}


def test_iosxr_leaves_out_ignored_vrfs(tmp_path: Path) -> None:
    (tmp_path / "show_bgp_all_all_neighbors.txt").write_text("")
    (tmp_path / "show_bgp_vrf_all_neighbors.txt").write_text(
        _xr_neighbor("10.0.0.1", "Established", "clab-mgmt")
    )
    batfish = [_session("10.0.0.3", True, "clab-mgmt")]
    assert IosXrValidator(tmp_path).validate_bgp_sessions(batfish) == {}


@pytest.mark.parametrize("output", ["", "% BGP instance 'default' not active\n"])
def test_iosxr_file_without_neighbors_is_compared(tmp_path: Path, output: str) -> None:
    (tmp_path / "show_bgp_all_all_neighbors.txt").write_text(output)
    assert IosXrValidator(tmp_path).validate_bgp_sessions(
        [_session("10.0.0.1", True)]
    ) == {
        "BGP session in VRF default to 10.0.0.1": (
            "device: no session, Batfish: established"
        )
    }
