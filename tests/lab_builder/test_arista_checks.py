"""Tests for Arista EOS validation check parsing.

Fixtures are real ``show`` output captured from cEOS 4.36.0.1F while building
the eos_bgp_med_best_path lab.
"""

from __future__ import annotations

import pytest

from lab_builder import validate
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
