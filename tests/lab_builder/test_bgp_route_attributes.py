"""Tests for the bgp_route_attributes check.

The Junos outputs are trimmed from the collected show data of
junos_bgp_export_active_route and junos_community_regex. IOSXE_OUTPUT is the
output of "show ip bgp <prefix>" on IOS-XE 17.03.08a. The other IOS-XE outputs
are trimmed from the "show ip bgp all detail" data of
iosxe_vrf_route_leaking_bgp_peering. The FRR outputs are trimmed `show bgp
vrf default ipv4 unicast <prefix> json` output from FRR 10.7.1. The EOS
output has the shape of the `show ip bgp ... | json` samples with
routeDetail in NAPALM's test data; it was not captured from a device.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from lab_builder import validate
from lab_builder.config import (
    ARISTA_CEOS,
    CISCO_CSR1000V,
    CISCO_N9KV,
    FRR,
    VJUNOS_ROUTER,
)
from lab_builder.models import NodeInfo, VendorProfile


def _run(
    monkeypatch: pytest.MonkeyPatch,
    profile: VendorProfile,
    output: str,
    table: str,
    prefix: str,
    **expected: Any,
) -> tuple[validate.CheckResult, list[str]]:
    commands: list[str] = []

    def run_command(node: NodeInfo, command: str) -> str:
        commands.append(command)
        return output

    monkeypatch.setattr(validate, "run_command", run_command)
    spec = {
        "type": "bgp_route_attributes",
        "node": "r1",
        "table": table,
        "prefix": prefix,
        **expected,
    }
    node = NodeInfo(name="r1", kind="linux", management_ip="192.0.2.1", profile=profile)
    [result] = validate.run_checks([node], [spec])
    return result, commands


def _junos_entry(
    protocol: str,
    as_path: str,
    active: bool,
    med: str | None = None,
    communities: list[str] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "active-tag": [{"data": "*"} if active else {}],
        "protocol-name": [{"data": protocol}],
    }
    if protocol != "BGP":
        return entry
    entry["local-preference"] = [{"data": "100"}]
    entry["bgp-path-attributes"] = [
        {"attr-as-path-effective": [{"attr-value": [{"data": as_path}]}]}
    ]
    if med is not None:
        entry["metric"] = [{"data": med}]
    if communities is not None:
        entry["communities"] = [{"community": [{"data": c} for c in communities]}]
    else:
        entry["communities"] = [{"extended-community": [{"data": "target:65000:1"}]}]
    return entry


def _junos_output(*entries: dict[str, Any]) -> str:
    table = {"table-name": [{"data": "inet.0"}], "rt": [{"rt-entry": list(entries)}]}
    return json.dumps({"route-information": [{"route-table": [table]}]})


def test_junos_inactive_bgp_path(monkeypatch: pytest.MonkeyPatch) -> None:
    # The static route is active; the BGP path is the best BGP path.
    output = _junos_output(
        _junos_entry("Static", "", active=True),
        _junos_entry("BGP", "64501 I", active=False, med="0"),
    )
    result, commands = _run(
        monkeypatch,
        VJUNOS_ROUTER,
        output,
        "inet.0",
        "192.0.2.0/26",
        as_path=64501,
        local_preference=100,
        med=0,
        communities=[],
        origin="igp",
    )
    assert result.passed, result.detail
    assert commands == [
        "show route table inet.0 192.0.2.0/26 exact detail | display json"
    ]


def test_junos_first_bgp_path_and_standard_communities(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = _junos_output(
        _junos_entry(
            "BGP",
            "(65003) 65001 ?",
            active=True,
            communities=["1:1", "no-export", "large:1:2:3"],
        ),
        _junos_entry("BGP", "65002 I", active=False),
    )
    result, _ = _run(
        monkeypatch,
        VJUNOS_ROUTER,
        output,
        "inet.0",
        "10.1.1.0/24",
        as_path="(65003) 65001",
        communities=["no-export", "1:1"],
        origin="incomplete",
    )
    assert result.passed, result.detail
    assert result.detail == (
        "10.1.1.0/24: as_path '(65003) 65001', local_preference 100, med None, "
        "communities ['1:1', 'no-export'], origin incomplete"
    )


def test_junos_no_route(monkeypatch: pytest.MonkeyPatch) -> None:
    output = json.dumps(
        {"route-information": [{"route-table": [{"table-name": [{"data": "inet.0"}]}]}]}
    )
    result, _ = _run(
        monkeypatch, VJUNOS_ROUTER, output, "inet.0", "192.0.2.0/26", med=0
    )
    assert not result.passed
    assert result.detail == "192.0.2.0/26: no best BGP path"


def _frr_output(**path: Any) -> str:
    return json.dumps(
        {
            "prefix": "192.0.2.0/26",
            "paths": [
                {
                    "aspath": {"string": "65099", "segments": []},
                    "origin": "incomplete",
                    "valid": True,
                },
                {"bestpath": {"overall": True}, "valid": True, **path},
            ],
        }
    )


FRR_RECEIVED = _frr_output(
    aspath={"string": "64500 64500 64500", "length": 3},
    origin="IGP",
    metric=50,
    community={"string": "65000:1 65000:2", "list": ["65000:1", "65000:2"]},
    largeCommunity={"string": "64500:1:1", "list": ["64500:1:1"]},
)
FRR_LOCAL = _frr_output(
    aspath={"string": "Local", "segments": [], "length": 0},
    origin="IGP",
    metric=50,
    locPrf=250,
    community={
        "string": "65000:1 65000:2 no-export",
        "list": ["65000:1", "65000:2", "noExport"],
    },
)


def test_frr_received_path(monkeypatch: pytest.MonkeyPatch) -> None:
    result, commands = _run(
        monkeypatch,
        FRR,
        FRR_RECEIVED,
        "default",
        "192.0.2.0/26",
        as_path="64500 64500 64500",
        med=50,
        communities=["65000:2", "65000:1"],
        origin="igp",
    )
    assert result.passed, result.detail
    assert commands == [
        "vtysh -c 'show bgp vrf default ipv4 unicast 192.0.2.0/26 json'"
    ]


def test_frr_local_path(monkeypatch: pytest.MonkeyPatch) -> None:
    result, _ = _run(
        monkeypatch,
        FRR,
        FRR_LOCAL,
        "default",
        "192.0.2.0/26",
        as_path="",
        local_preference=250,
        communities=["65000:1", "65000:2", "no-export"],
    )
    assert result.passed, result.detail


@pytest.mark.parametrize(
    "expected",
    [
        {"as_path": "64500 64501"},
        {"local_preference": 100},
        {"med": 0},
        {"communities": ["65000:1"]},
        {"origin": "egp"},
    ],
)
def test_wrong_value_fails(
    monkeypatch: pytest.MonkeyPatch, expected: dict[str, Any]
) -> None:
    result, _ = _run(
        monkeypatch,
        FRR,
        FRR_RECEIVED,
        "default",
        "192.0.2.0/26",
        **expected,
    )
    assert not result.passed


@pytest.mark.parametrize("output", ["{}", '{"warning": "View/Vrf is unknown"}'])
def test_frr_no_route(monkeypatch: pytest.MonkeyPatch, output: str) -> None:
    result, _ = _run(monkeypatch, FRR, output, "default", "192.0.2.0/26", origin="igp")
    assert not result.passed
    assert result.detail == "192.0.2.0/26: no best BGP path"


def _eos_output(active: bool) -> str:
    path = {
        "asPathEntry": {"asPathType": "External", "asPath": "65001 65002 ?"},
        "med": 0,
        "localPreference": 50,
        "routeType": {"active": active, "valid": True},
        "routeDetail": {"origin": "Incomplete", "communityList": ["65000:1"]},
    }
    entries = {"192.0.2.0/26": {"bgpRoutePaths": [path]}}
    return json.dumps({"vrfs": {"default": {"bgpRouteEntries": entries}}})


def test_arista(monkeypatch: pytest.MonkeyPatch) -> None:
    result, commands = _run(
        monkeypatch,
        ARISTA_CEOS,
        _eos_output(active=True),
        "default",
        "192.0.2.0/26",
        as_path="65001 65002",
        local_preference=50,
        med=0,
        communities=["65000:1"],
        origin="incomplete",
    )
    assert result.passed, result.detail
    assert commands == ["show bgp ipv4 unicast 192.0.2.0/26 detail vrf default | json"]


@pytest.mark.parametrize(
    "output",
    [_eos_output(active=False), '{"vrfs": {"default": {"bgpRouteEntries": {}}}}'],
)
def test_arista_no_best_path(monkeypatch: pytest.MonkeyPatch, output: str) -> None:
    result, _ = _run(monkeypatch, ARISTA_CEOS, output, "default", "192.0.2.0/26", med=0)
    assert not result.passed
    assert result.detail == "192.0.2.0/26: no best BGP path"


IOSXE_OUTPUT = """\
BGP routing table entry for 192.0.2.0/24, version 2
Paths: (1 available, best #1, table default)
  Not advertised to any peer
  Refresh Epoch 1
  64512
    10.0.1.1 from 10.0.1.1 (10.0.1.1)
      Origin IGP, metric 0, localpref 200, valid, external, best
      rx pathid: 0, tx pathid: 0x0
      Updated on Dec 31 2026 22:26:40 UTC
"""

# From "show ip bgp all detail", edited: the indent of the Paths line is removed,
# as "show ip bgp <prefix>" prints it. Kept for its communities and its
# received-only path.
IOSXE_TWO_PATHS_OUTPUT = """\
BGP routing table entry for 192.168.123.1/32, version 27
Paths: (2 available, best #2, table default)
  Not advertised to any peer
  Refresh Epoch 1
  65004 65001, (received-only)
    10.45.21.1 from 10.45.21.1 (192.168.1.44)
      Origin IGP, localpref 100, valid, external
      Community: 4:4
      Extended Community: RT:65001:11
      rx pathid: 0, tx pathid: 0
  Refresh Epoch 1
  65004 65001
    10.45.21.1 from 10.45.21.1 (192.168.1.44)
      Origin IGP, localpref 110, valid, external, best
      Community: 4:4
      Extended Community: RT:65001:11
      rx pathid: 0, tx pathid: 0x0
"""


def test_iosxe(monkeypatch: pytest.MonkeyPatch) -> None:
    result, commands = _run(
        monkeypatch,
        CISCO_CSR1000V,
        IOSXE_OUTPUT,
        "default",
        "192.0.2.0/24",
        as_path=64512,
        local_preference=200,
        med=0,
        communities=[],
        origin="igp",
    )
    assert result.passed, result.detail
    assert commands == ["show ip bgp 192.0.2.0/24"]


def test_iosxe_best_of_two_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    result, _ = _run(
        monkeypatch,
        CISCO_CSR1000V,
        IOSXE_TWO_PATHS_OUTPUT,
        "default",
        "192.168.123.1/32",
        as_path="65004 65001",
        local_preference=110,
        communities=["4:4"],
        origin="igp",
    )
    assert result.passed, result.detail
    assert "med None" in result.detail


def test_iosxe_local_path_in_vrf(monkeypatch: pytest.MonkeyPatch) -> None:
    output = """\
BGP routing table entry for 65003:1:192.168.123.1/32, version 20
  Paths: (1 available, best #1, table d1_ce)
  Not advertised to any peer
  Refresh Epoch 1
  Local
    10.13.11.1 (via vrf d1_ce) from 0.0.0.0 (192.168.123.31)
      Origin incomplete, metric 10880, localpref 100, weight 32768, valid, sourced, best
      Community: 1:1 1:2 1:3 1:4 1:5 1:6 1:7 1:8 1:9 1:10 1:11 1:12
        no-export
      Extended Community: RT:65003:11 Cost:pre-bestpath:128:10880
        0x8800:32768:0 0x8801:1:288 0x8802:65281:2560 0x8803:65281:1500
      rx pathid: 0, tx pathid: 0x0
"""
    result, commands = _run(
        monkeypatch,
        CISCO_CSR1000V,
        output,
        "d1_ce",
        "192.168.123.1/32",
        as_path="",
        med=10880,
        communities=[f"1:{i}" for i in range(1, 13)] + ["no-export"],
        origin="incomplete",
    )
    assert result.passed, result.detail
    assert commands == ["show ip bgp vpnv4 vrf d1_ce 192.168.123.1/32"]


def test_iosxe_no_route(monkeypatch: pytest.MonkeyPatch) -> None:
    result, _ = _run(
        monkeypatch,
        CISCO_CSR1000V,
        "% Network not in table",
        "default",
        "192.0.2.0/26",
        origin="igp",
    )
    assert not result.passed
    assert result.detail == "192.0.2.0/26: no best BGP path"


@pytest.mark.parametrize(
    "profile,output,command",
    [
        (
            FRR,
            "{}",
            "vtysh -c 'show bgp vrf red ipv6 unicast 2001:db8::/64 json'",
        ),
        (
            ARISTA_CEOS,
            '{"vrfs": {}}',
            "show bgp ipv6 unicast 2001:db8::/64 detail vrf red | json",
        ),
        (CISCO_CSR1000V, "", "show bgp vpnv6 unicast vrf red 2001:db8::/64"),
    ],
)
def test_ipv6_commands(
    monkeypatch: pytest.MonkeyPatch,
    profile: VendorProfile,
    output: str,
    command: str,
) -> None:
    result, commands = _run(
        monkeypatch, profile, output, "red", "2001:db8::/64", origin="igp"
    )
    assert not result.passed
    assert commands == [command]


@pytest.mark.parametrize("expected", [{}, {"aspath": "64500"}])
def test_missing_or_unknown_attribute_fails(
    monkeypatch: pytest.MonkeyPatch, expected: dict[str, Any]
) -> None:
    result, commands = _run(
        monkeypatch,
        FRR,
        FRR_RECEIVED,
        "default",
        "192.0.2.0/26",
        **expected,
    )
    assert not result.passed
    assert commands == []


def test_unimplemented_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    result, commands = _run(
        monkeypatch, CISCO_N9KV, "", "default", "192.0.2.0/26", origin="igp"
    )
    assert not result.passed
    assert result.detail == "bgp_route_attributes is not implemented for nx"
    assert commands == []


def test_command_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    result, _ = _run(monkeypatch, FRR, "% Unknown", "default", "192.0.2.0/26", med=0)
    assert not result.passed
    assert result.detail.startswith("command failed:")
