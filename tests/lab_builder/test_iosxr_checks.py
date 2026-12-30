"""Tests for the validate checks on Cisco IOS XR, and for vendors without one."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lab_builder import validate
from lab_builder.config import get_profile
from lab_builder.models import NodeInfo

_SNAPSHOTS = Path(__file__).parents[2] / "snapshots"
_VRF_LAB = _SNAPSHOTS / "iosxr_bgp_vrf_redistribute_connected" / "show" / "xr"
_VPNV4_PE1 = _SNAPSHOTS / "cisco_xr_ios_vpnv4" / "show" / "PE1"

# run_command does not send "terminal exec prompt no-timestamp".
_TIMESTAMP = "Wed Dec 30 10:00:00.000 UTC\n"
_REJECTED = "% Invalid input detected at '^' marker.\n"


def _run(
    kind: str, outputs: dict[str, str], spec: dict[str, str], monkeypatch
) -> validate.CheckResult:
    """Run one check against a node that prints outputs[command]."""
    monkeypatch.setattr(
        validate, "run_command", lambda node, command: _TIMESTAMP + outputs[command]
    )
    node = NodeInfo(
        name="r1", kind=kind, profile=get_profile(kind), management_ip="192.0.2.1"
    )
    (result,) = validate.run_checks([node], [{"node": "r1", **spec}])
    return result


@pytest.mark.parametrize(
    ("interface", "old", "new", "passed", "detail"),
    [
        ("GigabitEthernet0/0/0/0", "", "", True, "up"),
        ("Loopback1", "", "", True, "up"),
        (
            "Loopback1",
            "is up, line protocol is up",
            "is up, line protocol is down",
            False,
            "admin up, line protocol down",
        ),
        (
            "Loopback1",
            "is up, line protocol is up",
            "is administratively down, line protocol is administratively down",
            False,
            "admin down, line protocol down",
        ),
    ],
)
def test_interface_up(
    interface: str, old: str, new: str, passed: bool, detail: str, monkeypatch
) -> None:
    text = (_VRF_LAB / "show_interfaces.txt").read_text()
    block = next(
        b for b in text.split("\n\n") if b.lstrip().startswith(f"{interface} is ")
    )
    result = _run(
        "cisco_xrv",
        {f"show interfaces {interface}": block.lstrip().replace(old, new)},
        {"type": "interface_up", "interface": interface},
        monkeypatch,
    )
    assert (result.passed, result.detail) == (passed, f"{interface}: {detail}")


def test_interface_up_rejected(monkeypatch) -> None:
    result = _run(
        "cisco_xrv",
        {"show interfaces Loopback9": _REJECTED},
        {"type": "interface_up", "interface": "Loopback9"},
        monkeypatch,
    )
    assert (result.passed, result.detail) == (False, "Loopback9: not found")


def _routes(capture: Path) -> dict[str, str]:
    return {
        "show route": (capture / "show_route.txt").read_text(),
        "show route vrf all": (capture / "show_route_vrf_all.txt").read_text(),
    }


@pytest.mark.parametrize(
    ("capture", "table", "prefix", "exists"),
    [
        (_VPNV4_PE1, "default", "10.254.1.2/32", True),
        (_VPNV4_PE1, "management", "10.150.0.0/16", True),
        (_VPNV4_PE1, "default", "11.0.0.0/8", False),
        (_VPNV4_PE1, "blue", "11.0.0.0/8", True),
        (_VPNV4_PE1, "red", "11.0.0.0/8", False),
        (_VRF_LAB, "CUST", "198.51.100.0/24", True),
        (_VRF_LAB, "CUST2", "192.0.2.2/32", True),
        (_VRF_LAB, "CUST2", "192.0.2.1/32", False),
        # "% No matching routes found"
        (_VRF_LAB, "default", "198.51.100.0/24", False),
    ],
)
def test_route(
    capture: Path, table: str, prefix: str, exists: bool, monkeypatch
) -> None:
    spec = {"table": table, "prefix": prefix}
    for check, passed in (("route_exists", exists), ("route_absent", not exists)):
        result = _run(
            "cisco_xrv", _routes(capture), {"type": check, **spec}, monkeypatch
        )
        assert result.passed is passed, (check, result.detail)


@pytest.mark.parametrize("code", ["i L1", "i su", "R   ", "O E2", "S*  "])
def test_route_of_any_protocol(code: str, monkeypatch) -> None:
    """Including protocols that the XR route parser does not read."""
    table = f"Codes: C - connected\n\n{code} 10.9.9.0/24 [115/20] via 10.0.0.1\n"
    result = _run(
        "cisco_xrv",
        {"show route": table},
        {"type": "route_exists", "table": "default", "prefix": "10.9.9.0/24"},
        monkeypatch,
    )
    assert result.passed, result.detail


@pytest.mark.parametrize(
    ("table", "prefix", "output"),
    [
        ("default", "10.9.9.0/24", _REJECTED),
        ("CUST", "10.9.9.0/24", _REJECTED),
        ("absent", "10.9.9.0/24", None),
        ("CUST", "2001:db8::/64", None),
    ],
)
def test_route_absent_cannot_tell(
    table: str, prefix: str, output: str | None, monkeypatch
) -> None:
    outputs = _routes(_VRF_LAB)
    if output is not None:
        outputs = dict.fromkeys(outputs, output)
    result = _run(
        "cisco_xrv",
        outputs,
        {"type": "route_absent", "table": table, "prefix": prefix},
        monkeypatch,
    )
    assert not result.passed
    assert result.detail.startswith("cannot tell: ")


_BGP_PE1 = {
    command: (_VPNV4_PE1 / f"{command.replace(' ', '_')}.txt").read_text()
    for command in ("show bgp all all neighbors", "show bgp vrf all neighbors")
}


# A neighbor in the default VRF, and one in VRF red.
@pytest.mark.parametrize("neighbor", ["10.254.1.2", "11.1.1.2"])
@pytest.mark.parametrize("kind", ["cisco_xrv", "cisco_xrv9k"])
def test_bgp_peer_established(kind: str, neighbor: str, monkeypatch) -> None:
    spec = {"type": "bgp_peer_established", "neighbor": neighbor}
    result = _run(kind, _BGP_PE1, spec, monkeypatch)
    assert (result.passed, result.detail) == (True, f"{neighbor}: Established")

    idle = {
        command: output.replace("BGP state = Established", "BGP state = Idle")
        for command, output in _BGP_PE1.items()
    }
    result = _run(kind, idle, spec, monkeypatch)
    assert (result.passed, result.detail) == (False, f"{neighbor}: Idle")


def test_bgp_peer_in_two_vrfs(monkeypatch) -> None:
    """An address that is a neighbor in two VRFs must be Established in both."""
    outputs = {
        "show bgp all all neighbors": "BGP neighbor is 10.0.0.2\n"
        "  BGP state = Established\n",
        "show bgp vrf all neighbors": "BGP neighbor is 10.0.0.2, vrf red\n"
        "  BGP state = Active\n",
    }
    for check in ("bgp_peer_established", "bgp_peer_not_established"):
        spec = {"type": check, "neighbor": "10.0.0.2"}
        assert not _run("cisco_xrv", outputs, spec, monkeypatch).passed


def test_bgp_peer_established_aoscx(monkeypatch) -> None:
    spec = {"type": "bgp_peer_established", "neighbor": "10.0.0.2"}
    result = _run("aruba_aoscx", {}, spec, monkeypatch)
    assert (result.passed, result.detail) == (
        False,
        "bgp_peer_established is not implemented for aoscx",
    )


@pytest.mark.parametrize(
    "spec",
    [
        {"type": "interface_up", "interface": "Ethernet1"},
        {"type": "route_exists", "table": "default", "prefix": "10.9.9.0/24"},
        {"type": "bgp_peer_established", "neighbor": "10.0.0.2"},
    ],
)
def test_unknown_vendor_sends_no_command(spec: dict[str, str], monkeypatch) -> None:
    profile = replace(get_profile("frr"), name="other")
    monkeypatch.setattr(validate, "run_command", lambda *a: pytest.fail("sent"))
    node = NodeInfo(name="r1", kind="other", profile=profile, management_ip="192.0.2.1")
    (result,) = validate.run_checks([node], [{"node": "r1", **spec}])
    assert result.detail == f"{spec['type']} is not implemented for other"
