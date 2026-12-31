"""Tests for the route_absent and bgp_peer_not_established checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lab_builder import validate
from lab_builder.config import get_profile
from lab_builder.models import NodeInfo

_PASSIVE_LAB = Path(__file__).parents[2] / "snapshots" / "junos_bgp_passive" / "show"


def _node(kind: str, output: str, monkeypatch) -> NodeInfo:
    # XR's two BGP neighbor commands list different neighbors: only the first
    # one here has any.
    monkeypatch.setattr(
        validate,
        "run_command",
        lambda node, command, **context: (
            "" if command == "show bgp vrf all neighbors" else output
        ),
    )
    return NodeInfo(
        name="r1", kind=kind, profile=get_profile(kind), management_ip="192.0.2.1"
    )


def _run(node: NodeInfo, spec: dict[str, str]) -> validate.CheckResult:
    (result,) = validate.run_checks([node], [{"node": node.name, **spec}])
    return result


_JUNOS_NO_ROUTE = '{"route-information": [{}]}'
_JUNOS_ROUTE = (
    '{"route-information": [{"route-table": '
    '[{"table-name": [{"data": "inet.0"}], "rt": [{}]}]}]}'
)
_FORTIOS_TABLE = """\
Routing table for VRF=default(0)
C       10.0.12.0/30 is directly connected, port2, 00:00:57
"""
_NXOS_ROUTE = """\
IP Route Table for VRF "default"
10.9.9.0/24, ubest/mbest: 1/0
"""
_AOSCX_TABLE = """\
Displaying ipv4 routes selected for forwarding

VRF: default

10.0.12.0/31, vrf default
"""

_PREFIX = "10.9.9.0/24"

# kind, table, output with no route, output with the route, output of a command
# the device rejected or that says nothing about the route
_ROUTE_CASES = [
    ("juniper_vjunosrouter", "inet.0", _JUNOS_NO_ROUTE, _JUNOS_ROUTE, "{}"),
    (
        "arista_ceos",
        "default",
        '{"vrfs": {"default": {"routes": {}}}}',
        '{"vrfs": {"default": {"routes": {"10.9.9.0/24": {}}}}}',
        '{"vrfs": {}}',
    ),
    (
        "frr",
        "default",
        "{}\n",
        '{"10.9.9.0/24": [{}]}',
        "% VRF default not found",
    ),
    (
        "cisco_n9kv",
        "default",
        "% Route not found\n",
        _NXOS_ROUTE,
        "% Invalid command at '^' marker.",
    ),
    (
        "cisco_csr1000v",
        "default",
        "% Subnet not in table",
        "Routing entry for 10.9.9.0/24",
        "% Invalid input detected at '^' marker.",
    ),
    (
        "cisco_asav",
        "default",
        "% Network not in table",
        "Routing entry for 10.9.9.0 255.255.255.0",
        "ERROR: % Invalid input detected at '^' marker.",
    ),
    (
        "nokia_srsim",
        "Base",
        "No. of Routes: 0\n",
        "10.9.9.0/24   Remote  BGP\nNo. of Routes: 1\n",
        "MINOR: CLI Command not allowed for this user.",
    ),
    (
        "fortinet_fortigate",
        "default",
        _FORTIOS_TABLE,
        _FORTIOS_TABLE + "B       10.9.9.0/24 [20/0] via 10.0.12.2, port2\n",
        "Unknown action 0",
    ),
    (
        "aruba_aoscx",
        "default",
        _AOSCX_TABLE,
        _AOSCX_TABLE + "10.9.9.0/24, vrf default\n",
        "Invalid input: route",
    ),
    (
        "cisco_xrv",
        "default",
        "% No matching routes found\n",
        "Codes: C - connected\n\nB    10.9.9.0/24 [20/0] via 10.0.0.1, 00:00:04\n",
        "% Invalid input detected at '^' marker.",
    ),
]


@pytest.mark.parametrize(("kind", "table", "absent", "present", "error"), _ROUTE_CASES)
def test_route_absent(
    kind: str, table: str, absent: str, present: str, error: str, monkeypatch
) -> None:
    spec = {"type": "route_absent", "table": table, "prefix": _PREFIX}
    for output, passed in ((absent, True), (present, False), (error, False)):
        result = _run(_node(kind, output, monkeypatch), spec)
        assert (result.check_type, result.passed) == ("route_absent", passed), output


def test_route_absent_command_raises(monkeypatch) -> None:
    node = _node("juniper_vjunosrouter", "", monkeypatch)

    def fail(*a: object, **k: object) -> str:
        raise OSError("connection reset")

    monkeypatch.setattr(validate, "run_command", fail)
    result = _run(node, {"type": "route_absent", "table": "inet.0", "prefix": _PREFIX})
    assert not result.passed
    assert "command failed: connection reset" in result.detail


@pytest.mark.parametrize(
    ("kind", "output"),
    [("fortinet_fortigate", _FORTIOS_TABLE), ("aruba_aoscx", _AOSCX_TABLE)],
)
def test_route_absent_ipv6_in_ipv4_table(kind: str, output: str, monkeypatch) -> None:
    """These lookups list only IPv4 routes, so they cannot miss an IPv6 one."""
    spec = {"type": "route_absent", "table": "default", "prefix": "2001:db8::/64"}
    assert not _run(_node(kind, output, monkeypatch), spec).passed


_PEER = "10.0.0.2"


def _bgp_outputs(kind: str, state: str) -> str:
    """Output of the kind's BGP command with _PEER in state."""
    established = state == "Established"
    junos_peer = {
        "peer-address": [{"data": _PEER}],
        "peer-state": [{"data": state}],
    }
    summary = f"{_PEER} 4 65002 6 5 1 0 0 00:00:57 {1 if established else state}\n"
    return {
        "juniper_vjunosrouter": json.dumps(
            {"bgp-information": [{"bgp-peer": [junos_peer]}]}
        ),
        "arista_ceos": json.dumps(
            {
                "vrfs": {
                    "default": {"peerList": [{"peerAddress": _PEER, "state": state}]}
                }
            }
        ),
        "frr": json.dumps(
            {"default": {"ipv4Unicast": {"peers": {_PEER: {"state": state}}}}}
        ),
        "cisco_n9kv": summary,
        "fortinet_fortigate": summary,
        "cisco_csr1000v": f"BGP neighbor is {_PEER},  remote AS 65002\n"
        f"  BGP state = {state}\n",
        "cisco_xrv": f"BGP neighbor is {_PEER}\n  BGP state = {state}\n",
        "cisco_asav": f"BGP neighbor is {_PEER},  context single_vf,  remote AS 65002\n"
        f"  BGP state = {state}\n",
        "nokia_srsim": f"{_PEER}\n  65002 6 0 00h00m57s "
        f"{'1/1/1' if established else state}\n",
    }[kind]


@pytest.mark.parametrize(
    "kind",
    [
        "juniper_vjunosrouter",
        "arista_ceos",
        "frr",
        "cisco_n9kv",
        "fortinet_fortigate",
        "cisco_csr1000v",
        "nokia_srsim",
        "cisco_xrv",
        "cisco_asav",
    ],
)
def test_bgp_peer_not_established(kind: str, monkeypatch) -> None:
    spec = {"type": "bgp_peer_not_established", "neighbor": _PEER}
    for state, passed in (("Active", True), ("Established", False)):
        result = _run(_node(kind, _bgp_outputs(kind, state), monkeypatch), spec)
        assert result.check_type == "bgp_peer_not_established"
        assert (result.passed, result.detail) == (passed, f"{_PEER}: {state}")

    missing = {**spec, "neighbor": "10.0.0.99"}
    node = _node(kind, _bgp_outputs(kind, "Active"), monkeypatch)
    result = _run(node, missing)
    assert not result.passed
    assert "peer not found" in result.detail

    node = _node(kind, "% Invalid input detected at '^' marker.", monkeypatch)
    assert not _run(node, spec).passed


@pytest.mark.parametrize(
    ("router", "neighbor", "passed"),
    [
        # passive on both ends
        ("r1", "10.0.12.1", True),
        ("r2", "10.0.12.0", True),
        # one end active
        ("r1", "10.0.13.1", False),
        ("r3", "10.0.13.0", False),
    ],
)
def test_bgp_peer_not_established_junos_bgp_passive(
    router: str, neighbor: str, passed: bool, monkeypatch
) -> None:
    output = (
        _PASSIVE_LAB / router / "show_bgp_neighbor_|_display_json.txt"
    ).read_text()
    node = _node("juniper_vjunosrouter", output, monkeypatch)
    spec = {"type": "bgp_peer_not_established", "neighbor": neighbor}
    assert _run(node, spec).passed is passed
