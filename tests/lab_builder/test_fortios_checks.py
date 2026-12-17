"""Tests for Fortinet FortiOS health and validation check parsing.

Fixtures are FortiOS 8.0.3 output captured under containerlab.
"""

from __future__ import annotations

from lab_builder import health, validate
from lab_builder.config import FORTIGATE, get_profile
from lab_builder.models import NodeInfo

BGP_SUMMARY = """\

VRF default(0) BGP router identifier 10.255.0.1, local AS number 65001
BGP table version is 2

Neighbor  V         AS MsgRcvd MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
10.0.12.2 4      65002       6       5        1    0    0 00:00:57        1
10.0.13.2 4      65003       0       0        0    0    0    never Idle

Total number of neighbors 2
"""

OSPF_NEIGHBOR = """\
OSPF process 0, VRF default(0):
Neighbor ID     Pri   State           Dead Time   Address         Interface
10.255.0.3        1   Full/ -         00:00:37    10.0.13.2       port3
10.255.0.4        1   Init/ -         00:00:37    10.0.14.2       port4
"""

INTERFACE_PHYSICAL = """\
== [onboard]
\t==[port1]
\t\tmode: static
\t\tip: 172.20.20.2 255.255.255.0
\t\tstatus: up
\t\tspeed: 10000Mbps (Duplex: full)
\t==[port2]
\t\tmode: static
\t\tip: 10.0.12.1 255.255.255.252
\t\tstatus: down
\t\tspeed: 10000Mbps (Duplex: full)
"""

ROUTING_TABLE = """\
Codes: K - kernel, C - connected, S - static, R - RIP, B - BGP
       O - OSPF, IA - OSPF inter area
       * - candidate default

Routing table for VRF=default(0)
S*      0.0.0.0/0 [10/0] via 172.20.20.1, port1, 00:01:08, [1/0]
C       10.0.12.0/30 is directly connected, port2, 00:00:57
O       10.255.0.3/32 [110/1] via 10.0.13.2, port3, 00:00:39, [1/0]
B       198.51.100.0/24 [20/0] via 10.0.12.2 (recursive is directly connected, port2), 00:00:48, [1/0]

Routing table for VRF=1
C       10.1.0.0/24 is directly connected, port4, 00:00:57
"""


def _node(output_by_command: dict[str, str], monkeypatch) -> NodeInfo:
    def fake_run(node: NodeInfo, command: str, timeout: int = 60) -> str:
        return output_by_command[command]

    monkeypatch.setattr(health, "run_command", fake_run)
    monkeypatch.setattr(validate, "run_command", fake_run)
    return NodeInfo(
        name="fgt",
        kind=FORTIGATE.containerlab_kind,
        profile=FORTIGATE,
        management_ip="172.20.20.2",
    )


def test_profile() -> None:
    assert get_profile("fortinet_fortigate") is FORTIGATE
    assert FORTIGATE.name == "fortios"


def test_bgp_neighbor_states() -> None:
    assert health.fortios_bgp_neighbor_states(BGP_SUMMARY) == {
        "10.0.12.2": "Established",
        "10.0.13.2": "Idle",
    }


def test_health_bgp(monkeypatch) -> None:
    command = "get router info bgp summary"
    node = _node({command: BGP_SUMMARY}, monkeypatch)
    assert health.check_bgp_established(node) is False

    established = BGP_SUMMARY.replace("   never Idle", "00:00:30        0")
    node = _node({command: established}, monkeypatch)
    assert health.check_bgp_established(node) is True

    # BGP configured with no neighbors prints only the header.
    node = _node({command: BGP_SUMMARY.split("Neighbor ")[0]}, monkeypatch)
    assert health.check_bgp_established(node) is None


def test_health_ospf(monkeypatch) -> None:
    command = "get router info ospf neighbor"
    node = _node({command: OSPF_NEIGHBOR}, monkeypatch)
    assert health.check_ospf_full(node) is False

    full = OSPF_NEIGHBOR.replace("Init/ -", "Full/ -")
    node = _node({command: full}, monkeypatch)
    assert health.check_ospf_full(node) is True

    node = _node({command: "\n"}, monkeypatch)
    assert health.check_ospf_full(node) is None


def test_isis_and_platform_warnings_not_checked(monkeypatch) -> None:
    node = _node({}, monkeypatch)
    assert health.check_isis_up(node) is None
    assert health.check_platform_warnings(node) == []


def test_interface_up(monkeypatch) -> None:
    node = _node({"get system interface physical": INTERFACE_PHYSICAL}, monkeypatch)
    assert validate.check_interface_up(node, "port1").passed
    result = validate.check_interface_up(node, "port2")
    assert not result.passed
    assert result.detail == "port2: down"
    result = validate.check_interface_up(node, "port9")
    assert not result.passed
    assert result.detail == "port9: not found"


def test_route_exists(monkeypatch) -> None:
    node = _node({"get router info routing-table all": ROUTING_TABLE}, monkeypatch)
    assert validate.check_route_exists(node, "default", "198.51.100.0/24").passed
    assert validate.check_route_exists(node, "default", "0.0.0.0/0").passed
    assert validate.check_route_exists(node, "default", "10.255.0.3/32").passed
    # The next hop of a route is not its prefix.
    assert not validate.check_route_exists(node, "default", "10.0.12.2/32").passed
    assert not validate.check_route_exists(node, "default", "10.1.0.0/24").passed
    assert validate.check_route_exists(node, "1", "10.1.0.0/24").passed


def test_bgp_peer_established(monkeypatch) -> None:
    node = _node({"get router info bgp summary": BGP_SUMMARY}, monkeypatch)
    assert validate.check_bgp_peer_established(node, "10.0.12.2").passed
    result = validate.check_bgp_peer_established(node, "10.0.13.2")
    assert not result.passed
    assert result.detail == "10.0.13.2: Idle"
    result = validate.check_bgp_peer_established(node, "10.0.99.2")
    assert result.detail == "10.0.99.2: peer not found"
