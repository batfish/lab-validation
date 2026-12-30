"""Tests for Arista EOS validation check parsing.

Fixtures are real ``show`` output captured from cEOS 4.36.0.1F while building
the eos_bgp_med_best_path lab.
"""

from __future__ import annotations

import json

import pytest

from lab_builder import health, validate
from lab_builder.config import ARISTA_CEOS
from lab_builder.models import NodeInfo

# "show ip route vrf default 192.0.2.64/26 | json": an iBGP route via 10.0.12.1.
ROUTE_IBGP = """\
{
    "vrfs": {
        "default": {
            "routingDisabled": false,
            "allRoutesProgrammedHardware": true,
            "allRoutesProgrammedKernel": true,
            "defaultRouteState": "notSet",
            "routes": {
                "192.0.2.64/26": {
                    "hardwareProgrammed": true,
                    "routeType": "iBGP",
                    "routeLeaked": false,
                    "kernelProgrammed": true,
                    "preference": 200,
                    "metric": 10,
                    "routeAction": "forward",
                    "directlyConnected": false,
                    "vias": [
                        {
                            "nexthopAddr": "10.0.12.1",
                            "interface": "Ethernet1"
                        }
                    ]
                }
            }
        }
    }
}
"""

# "show ip route vrf default 192.0.2.1/32 | json": no such route.
ROUTE_ABSENT = """\
{
    "vrfs": {
        "default": {
            "routingDisabled": false,
            "allRoutesProgrammedHardware": true,
            "allRoutesProgrammedKernel": true,
            "defaultRouteState": "notSet",
            "routes": {}
        }
    }
}
"""


# "show bgp neighbors vrf all | json" from cEOS 4.36.0.1F, with all but three
# fields of each peer removed. 192.168.255.2 and fd00:255::2 are active only for
# EVPN, fd00:1::1 only for IPv6 unicast, and fd00:9::9 for no address family.
BGP_NEIGHBORS = """\
{"vrfs": {
    "default": {"peerList": [
        {"peerAddress": "10.0.0.1", "vrf": "default", "state": "Established"},
        {"peerAddress": "10.9.9.8", "vrf": "default", "state": "Idle"},
        {"peerAddress": "192.168.255.2", "vrf": "default", "state": "Established"},
        {"peerAddress": "fd00:1::1", "vrf": "default", "state": "Established"},
        {"peerAddress": "fd00:9::9", "vrf": "default", "state": "Idle"},
        {"peerAddress": "fd00:255::2", "vrf": "default", "state": "Established"}
    ]},
    "BLUE": {"peerList": [
        {"peerAddress": "10.0.0.1", "vrf": "BLUE", "state": "Established"},
        {"peerAddress": "fd00:2::1", "vrf": "BLUE", "state": "Established"}
    ]},
    "RED": {"peerList": [
        {"peerAddress": "10.0.0.1", "vrf": "RED", "state": "Established"}
    ]}
}}
"""

# The same command on a node whose only peer is in a VRF.
VRF_ONLY_NEIGHBORS = """\
{"vrfs": {"GREEN": {"peerList": [
    {"peerAddress": "10.0.0.0", "vrf": "GREEN", "state": "Established"}
]}}}
"""

# On nodes without "router bgp", and with it but no neighbors.
BGP_INACTIVE = '{"errors": ["BGP inactive"]}'
NO_NEIGHBORS = '{"vrfs": {"default": {"peerList": []}}}'
# Not captured: the answer of a command EOS cannot print as JSON.
UNCONVERTED = '{"errors": ["This is an unconverted command"]}'


def _mixed_states() -> str:
    """BGP_NEIGHBORS with the RED session to 10.0.0.1 down."""
    data = json.loads(BGP_NEIGHBORS)
    data["vrfs"]["RED"]["peerList"][0]["state"] = "Active"
    return json.dumps(data)


@pytest.fixture()
def eos_node() -> NodeInfo:
    return NodeInfo(
        name="r1", kind="arista_ceos", profile=ARISTA_CEOS, management_ip="1.2.3.4"
    )


def _patch_run_command(monkeypatch, output: str) -> None:
    monkeypatch.setattr(validate, "run_command", lambda *a, **k: output)


class TestAristaValidateRouteNextHops:
    def test_match(self, monkeypatch, eos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_IBGP)
        result = validate.check_route_next_hops(
            eos_node, "default", "192.0.2.64/26", ["10.0.12.1"], 10
        )
        assert result.passed, result.detail
        assert result.detail == "192.0.2.64/26: via ['10.0.12.1'], metric 10"

    def test_wrong_next_hop(self, monkeypatch, eos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_IBGP)
        result = validate.check_route_next_hops(
            eos_node, "default", "192.0.2.64/26", ["10.0.14.1"], None
        )
        assert not result.passed

    def test_wrong_metric(self, monkeypatch, eos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_IBGP)
        result = validate.check_route_next_hops(
            eos_node, "default", "192.0.2.64/26", ["10.0.12.1"], 100
        )
        assert not result.passed

    def test_absent(self, monkeypatch, eos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_ABSENT)
        result = validate.check_route_next_hops(
            eos_node, "default", "192.0.2.1/32", ["10.0.12.1"], None
        )
        assert not result.passed
        assert result.detail == "192.0.2.1/32: no route"


@pytest.mark.parametrize(
    "neighbor",
    ["10.0.0.1", "192.168.255.2", "fd00:1::1", "fd00:2::1", "fd00:255::2"],
)
def test_bgp_peer_established(neighbor: str, monkeypatch, eos_node: NodeInfo) -> None:
    commands: list[str] = []

    def run(node: NodeInfo, command: str) -> str:
        commands.append(command)
        return BGP_NEIGHBORS

    monkeypatch.setattr(validate, "run_command", run)
    result = validate.check_bgp_peer_established(eos_node, neighbor)
    assert result.passed, result.detail
    assert commands == ["show bgp neighbors vrf all | json"]
    assert not validate.check_bgp_peer_not_established(eos_node, neighbor).passed


def test_bgp_peer_in_vrf_only(monkeypatch, eos_node: NodeInfo) -> None:
    _patch_run_command(monkeypatch, VRF_ONLY_NEIGHBORS)
    assert validate.check_bgp_peer_established(eos_node, "10.0.0.0").passed


def test_bgp_peer_states_over_vrfs(monkeypatch, eos_node: NodeInfo) -> None:
    _patch_run_command(monkeypatch, _mixed_states())
    result = validate.check_bgp_peer_established(eos_node, "10.0.0.1")
    assert not result.passed
    assert result.detail == "10.0.0.1: Established, Established, Active"
    assert not validate.check_bgp_peer_not_established(eos_node, "10.0.0.1").passed


@pytest.mark.parametrize("output", [UNCONVERTED, "% Invalid input"])
def test_bgp_peer_command_failed(output: str, monkeypatch, eos_node: NodeInfo) -> None:
    _patch_run_command(monkeypatch, output)
    for check in (
        validate.check_bgp_peer_established,
        validate.check_bgp_peer_not_established,
    ):
        result = check(eos_node, "10.0.0.1")
        assert not result.passed
        assert "command failed" in result.detail


def test_bgp_peer_inactive(monkeypatch, eos_node: NodeInfo) -> None:
    _patch_run_command(monkeypatch, BGP_INACTIVE)
    result = validate.check_bgp_peer_not_established(eos_node, "10.0.0.1")
    assert not result.passed
    assert "peer not found" in result.detail


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (BGP_NEIGHBORS, False),  # 10.9.9.8 and fd00:9::9 are down
        (VRF_ONLY_NEIGHBORS, True),
        (VRF_ONLY_NEIGHBORS.replace("Established", "Active"), False),
        (BGP_INACTIVE, None),
        (NO_NEIGHBORS, None),
        (UNCONVERTED, False),
        ("% Invalid input", False),
    ],
)
def test_health_check_bgp(
    output: str, expected: bool | None, monkeypatch, eos_node: NodeInfo
) -> None:
    monkeypatch.setattr(health, "run_command", lambda *a, **k: output)
    assert health.check_bgp_established(eos_node) is expected
