"""Tests for Nokia SR OS health and validation check parsing.

Fixtures are real ``show`` output captured from a running SR-SIM (SR OS
26.3.R1) while building the srsim-ceos-ebgp lab.
"""

from __future__ import annotations

import pytest

from lab_builder import health, validate
from lab_builder.config import NOKIA_SRSIM
from lab_builder.models import NodeInfo

# Real "show router bgp summary" neighbor block: peer address on its own line,
# then a line whose state column is "1/1/1" (Rcv/Act/Sent) when established.
BGP_SUMMARY_ESTABLISHED = """\
===============================================================================
 BGP Router ID:1.1.1.1          AS:65001       Local AS:65001
===============================================================================
BGP Admin State         : Up          BGP Oper State              : Up
===============================================================================
Neighbor
Description
                   AS PktRcvd InQ  Up/Down   State|Rcv/Act/Sent (Addr Family)
                      PktSent OutQ
-------------------------------------------------------------------------------
10.0.0.1
                65002      10    0 00h02m19s 1/1/1 (IPv4)
                            9    0
-------------------------------------------------------------------------------
"""

# Same format but the peer is still coming up: state column is a word.
BGP_SUMMARY_CONNECT = """\
===============================================================================
Neighbor
                   AS PktRcvd InQ  Up/Down   State|Rcv/Act/Sent (Addr Family)
-------------------------------------------------------------------------------
10.0.0.1
                65002       0    0 00h00m05s Connect
-------------------------------------------------------------------------------
"""

BGP_NOT_CONFIGURED = (
    "MINOR: CLI #2005: Error while processing command - BGP is not configured"
)

ROUTE_TABLE = """\
===============================================================================
Route Table (Router: Base)
===============================================================================
Dest Prefix[Flags]                            Type    Proto     Age        Pref
      Next Hop[Interface Name]                                    Metric
-------------------------------------------------------------------------------
1.1.1.1/32                                    Local   Local     00h02m30s  0
       system                                                       0
2.2.2.2/32                                    Remote  BGP       00h02m14s  170
       10.0.0.1                                                     0
10.0.0.0/31                                   Local   Local     00h02m17s  0
       to-r2                                                        0
-------------------------------------------------------------------------------
"""


@pytest.fixture()
def sros_node() -> NodeInfo:
    return NodeInfo(
        name="r1", kind="nokia_srsim", profile=NOKIA_SRSIM, management_ip="1.2.3.4"
    )


def _patch_run_command(monkeypatch, module, output: str) -> None:
    monkeypatch.setattr(module, "run_command", lambda *a, **k: output)


class TestSrosHealthBgp:
    def test_established(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, BGP_SUMMARY_ESTABLISHED)
        assert health.check_bgp_established(sros_node) is True

    def test_not_established(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, BGP_SUMMARY_CONNECT)
        assert health.check_bgp_established(sros_node) is False

    def test_not_configured(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, BGP_NOT_CONFIGURED)
        assert health.check_bgp_established(sros_node) is None


class TestSrosValidateBgpPeer:
    def test_established(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY_ESTABLISHED)
        result = validate.check_bgp_peer_established(sros_node, "10.0.0.1")
        assert result.passed
        assert "Established" in result.detail

    def test_not_established(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY_CONNECT)
        result = validate.check_bgp_peer_established(sros_node, "10.0.0.1")
        assert not result.passed
        assert "Connect" in result.detail

    def test_peer_not_found(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY_ESTABLISHED)
        result = validate.check_bgp_peer_established(sros_node, "10.9.9.9")
        assert not result.passed
        assert "not found" in result.detail


class TestSrosValidateRouteExists:
    def test_route_present(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_TABLE)
        result = validate.check_route_exists(sros_node, "Base", "2.2.2.2/32")
        assert result.passed

    def test_route_absent(self, monkeypatch, sros_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_TABLE)
        result = validate.check_route_exists(sros_node, "Base", "3.3.3.3/32")
        assert not result.passed


# Real "show router ospf neighbor" from an SR-SIM (SR OS 26.3.R1): each
# neighbor row starts with the interface name, and the Area-Id is on the line
# below it.
OSPF_NEIGHBOR_FULL = """\
===============================================================================
Rtr Base OSPFv2 Instance 0 Neighbors
===============================================================================
Interface-Name                   Rtr Id          State      Pri  RetxQ   TTL
   Area-Id
-------------------------------------------------------------------------------
to-r2                            2.2.2.2         Full       1    0       39
   0.0.0.0
-------------------------------------------------------------------------------
No. of Neighbors: 1
===============================================================================
"""


def test_sros_ospf_full(monkeypatch, sros_node) -> None:
    _patch_run_command(monkeypatch, health, OSPF_NEIGHBOR_FULL)
    assert health._sros_check_ospf(sros_node) is True


def test_sros_ospf_not_full(monkeypatch, sros_node) -> None:
    output = OSPF_NEIGHBOR_FULL.replace("Full      ", "ExchStart ")
    _patch_run_command(monkeypatch, health, output)
    assert health._sros_check_ospf(sros_node) is False


def test_sros_ospf_no_neighbors(monkeypatch, sros_node) -> None:
    output = OSPF_NEIGHBOR_FULL.split("to-r2")[0] + "No. of Neighbors: 0\n"
    _patch_run_command(monkeypatch, health, output)
    assert health._sros_check_ospf(sros_node) is None


# Rows of "show router interface" from an SR-SIM (SR OS 26.3.R1).
ROUTER_INTERFACES = """\
===============================================================================
Interface Table (Router: Base)
===============================================================================
Interface-Name                   Adm       Opr(v4/v6)  Mode    Port/SapId
   IP-Address                                                  PfxState
-------------------------------------------------------------------------------
down                             Down      Down/Down   Network loopback
   10.1.0.2/32                                                 n/a
dual                             Up        Up/Up       Network loopback
   10.1.0.3/32                                                 n/a
   2001:db8::3/128                                             PREFERRED
   fe80::1ef9:ff:fe00:0/64                                     PREFERRED
name-of-thirty-two-characters-xx Up        Up/Down     Network loopback
   10.1.0.8/32                                                 n/a
no-address                       Up        Down/Down   Network loopback
   -                                                           -
to r2                            Up        Up/Down     Network loopback
   10.1.0.6/32                                                 n/a
to-r1-down                       Up        Up/Down     Network loopback
   10.1.0.5/32                                                 n/a
to-r1-up                         Up        Up/Down     Network loopback
   10.1.0.4/32                                                 n/a
up                               Up        Up/Down     Network loopback
   10.1.0.1/32                                                 n/a
v6-only                          Up        Down/Up     Network loopback
   2001:db8::1/128                                             PREFERRED
   fe80::1ef9:ff:fe00:0/64                                     PREFERRED
-------------------------------------------------------------------------------
Interfaces : 9
===============================================================================
"""


@pytest.mark.parametrize(
    "interface",
    [
        "up",
        "v6-only",
        "dual",
        "to r2",
        "to-r1-down",
        "name-of-thirty-two-characters-xx",
    ],
)
def test_sros_interface_up(monkeypatch, sros_node: NodeInfo, interface: str) -> None:
    _patch_run_command(monkeypatch, validate, ROUTER_INTERFACES)
    result = validate.check_interface_up(sros_node, interface)
    assert result.passed
    assert result.detail == f"{interface}: up"


@pytest.mark.parametrize(
    "interface,detail",
    [
        ("down", "down: admin Down, oper Down/Down"),
        ("no-address", "no-address: admin Up, oper Down/Down"),
        # Each is the start of another interface's name.
        ("to-r1", "to-r1: not found"),
        ("to", "to: not found"),
    ],
)
def test_sros_interface_not_up(
    monkeypatch, sros_node: NodeInfo, interface: str, detail: str
) -> None:
    _patch_run_command(monkeypatch, validate, ROUTER_INTERFACES)
    result = validate.check_interface_up(sros_node, interface)
    assert not result.passed
    assert result.detail == detail


@pytest.mark.parametrize(
    "row,passed",
    [
        # Made-up rows: a single oper state, and a name on a line of its own.
        ("to-r2    Up      Up      Network 1/1/c1/1", True),
        ("to-r2    Up      Down    Network 1/1/c1/1", False),
        ("to-r2    Down    Up/Up   Network 1/1/c1/1", False),
        ("to-r2\n         Up      Up/Down IES     1/1/c1/1", True),
    ],
)
def test_sros_interface_up_row_forms(
    monkeypatch, sros_node: NodeInfo, row: str, passed: bool
) -> None:
    _patch_run_command(monkeypatch, validate, row + "\n")
    assert validate.check_interface_up(sros_node, "to-r2").passed is passed
