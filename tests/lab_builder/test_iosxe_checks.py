"""Tests for Cisco IOS-XE (CSR1000v) health and validation check parsing.

Fixtures are real CSR1000v output: IOS-XE 16.4 excerpts from the
eos_iosxe_aws_demo, iosxe_bgp_confederation, and
iosxe_vrf_route_leaking_bgp_peering snapshots, and IOS-XE 17.3 output
captured while building iosxe_csr_ebgp.
"""

from __future__ import annotations

import pytest

import lab_builder.collector as collector
from lab_builder import health, validate
from lab_builder.collector import collect_node
from lab_builder.config import CISCO_CSR1000V, get_profile
from lab_builder.models import NodeInfo
from lab_builder.snapshot import _eth_to_vendor_interface

BGP_NEIGHBORS = """\
For address family: IPv4 Unicast
BGP neighbor is 10.10.100.1,  remote AS 65000, external link
  BGP version 4, remote router ID 1.1.1.1
  BGP state = Established, up for 00:41:32
  Last read 00:00:23, last write 00:00:52, hold time is 180, keepalive interval is 60 seconds

BGP neighbor is 169.254.25.161,  remote AS 64512, external link
  BGP version 4, remote router ID 0.0.0.0
  BGP state = Idle
  Configured hold time is 30, keepalive interval is 10 seconds

For address family: IPv6 Unicast

For address family: L2VPN E-VPN
"""

OSPF_NEIGHBORS = """\
Neighbor ID     Pri   State           Dead Time   Address         Interface
192.168.123.3     1   FULL/DR         00:00:32    10.13.21.2      GigabitEthernet2
192.168.123.2     1   FULL/BDR        00:00:38    10.12.11.2      GigabitEthernet1
"""

# OSPF_NEIGHBORS with the second neighbor edited to EXSTART.
OSPF_NEIGHBORS_EXSTART = OSPF_NEIGHBORS.replace("FULL/BDR", "EXSTART/BDR")

CLNS_NEIGHBORS = """\



Tag null:
System Id       Interface     SNPA                State  Holdtime  Type Protocol
r2              Gi2           aac1.ab9c.f391      Up     28        L2   IS-IS"""

# CLNS_NEIGHBORS with the adjacency edited to Init.
CLNS_NEIGHBORS_INIT = CLNS_NEIGHBORS.replace("Up    ", "Init  ")

SHOW_VRF = """\
  Name                             Default RD            Protocols   Interfaces
  vrf1                             65001:1               ipv4        Lo1231
  vrf2                             65001:2               ipv4        Lo1232
                                                                     Gi2
                                                                     Gi1
                                                                     Gi10
"""

ROUTE_PRESENT = """\



Routing entry for 10.255.0.2/32
  Known via "ospf 1", distance 110, metric 2, type intra area
  Last update from 10.0.12.2 on GigabitEthernet2, 00:00:39 ago
  Routing Descriptor Blocks:
  * 10.0.12.2, from 10.255.0.2, 00:00:39 ago, via GigabitEthernet2
      Route metric is 2, traffic share count is 1"""

SHOW_VRF_17_3 = """\



  Name                             Default RD            Protocols   Interfaces
  clab-mgmt                        <not set>             ipv4,ipv6   Gi1
  tenant                           65001:1               ipv4        Lo100"""


def _node(output_by_command: dict[str, str], monkeypatch) -> NodeInfo:
    def fake_run(node: NodeInfo, command: str, timeout: int = 60) -> str:
        return output_by_command[command]

    monkeypatch.setattr(health, "run_command", fake_run)
    monkeypatch.setattr(validate, "run_command", fake_run)

    class FakeConnection:
        def send_command(self, command: str, read_timeout: int = 60) -> str:
            return output_by_command[command]

        def disconnect(self) -> None:
            pass

    monkeypatch.setattr(collector, "connect", lambda node, **kwargs: FakeConnection())
    return NodeInfo(
        name="r1",
        kind="cisco_csr1000v",
        profile=CISCO_CSR1000V,
        management_ip="172.20.20.2",
    )


def test_profile_registered() -> None:
    assert get_profile("cisco_csr1000v") is CISCO_CSR1000V


def test_eth1_maps_to_gigabitethernet2() -> None:
    node = NodeInfo(
        name="r1", kind="cisco_csr1000v", profile=CISCO_CSR1000V, management_ip=""
    )
    assert _eth_to_vendor_interface("eth1", node) == "GigabitEthernet2"
    assert _eth_to_vendor_interface("eth3", node) == "GigabitEthernet4"


def test_bgp_neighbor_states() -> None:
    assert health.iosxe_bgp_neighbor_states(BGP_NEIGHBORS) == {
        "10.10.100.1": ["Established"],
        "169.254.25.161": ["Idle"],
    }


def test_health_bgp(monkeypatch) -> None:
    node = _node({"show ip bgp all neighbor": BGP_NEIGHBORS}, monkeypatch)
    assert health.check_bgp_established(node) is False


def test_health_bgp_all_established(monkeypatch) -> None:
    established = BGP_NEIGHBORS.replace("BGP state = Idle", "BGP state = Established")
    node = _node({"show ip bgp all neighbor": established}, monkeypatch)
    assert health.check_bgp_established(node) is True


def test_health_bgp_not_configured(monkeypatch) -> None:
    node = _node({"show ip bgp all neighbor": ""}, monkeypatch)
    assert health.check_bgp_established(node) is None


@pytest.mark.parametrize(
    ("output", "expected"),
    [(OSPF_NEIGHBORS, True), (OSPF_NEIGHBORS_EXSTART, False), ("", None)],
)
def test_health_ospf(output: str, expected: bool | None, monkeypatch) -> None:
    node = _node({"show ip ospf neighbor": output}, monkeypatch)
    assert health.check_ospf_full(node) is expected


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (CLNS_NEIGHBORS, True),
        (CLNS_NEIGHBORS_INIT, False),
        ("% CLNS is not enabled\n", None),
    ],
)
def test_health_isis(output: str, expected: bool | None, monkeypatch) -> None:
    node = _node({"show clns neighbors": output}, monkeypatch)
    assert health.check_isis_up(node) is expected


def test_validate_bgp_peer(monkeypatch) -> None:
    node = _node({"show ip bgp all neighbor": BGP_NEIGHBORS}, monkeypatch)
    assert validate.check_bgp_peer_established(node, "10.10.100.1").passed
    idle = validate.check_bgp_peer_established(node, "169.254.25.161")
    assert not idle.passed
    assert idle.detail == "169.254.25.161: Idle"
    missing = validate.check_bgp_peer_established(node, "192.0.2.1")
    assert missing.detail == "192.0.2.1: peer not found"


@pytest.mark.parametrize(
    ("first_line", "passed"),
    [
        ("GigabitEthernet2 is up, line protocol is up", True),
        # IOS-XE 17.3 form.
        ("GigabitEthernet2 is up, line protocol is up ", True),
        ("GigabitEthernet2 is administratively down, line protocol is down", False),
        ("GigabitEthernet2 is up, line protocol is down", False),
    ],
)
def test_validate_interface_up(first_line: str, passed: bool, monkeypatch) -> None:
    output = first_line + "\n  Hardware is CSR vNIC, address is 0c1e.851c.8100\n"
    node = _node({"show interfaces GigabitEthernet2": output}, monkeypatch)
    assert validate.check_interface_up(node, "GigabitEthernet2").passed is passed


@pytest.mark.parametrize(
    ("table", "command"),
    [
        ("default", "show ip route 10.255.0.2 255.255.255.255"),
        ("vrf1", "show ip route vrf vrf1 10.255.0.2 255.255.255.255"),
    ],
)
def test_validate_route_exists(table: str, command: str, monkeypatch) -> None:
    node = _node({command: ROUTE_PRESENT}, monkeypatch)
    assert validate.check_route_exists(node, table, "10.255.0.2/32").passed


def test_validate_route_absent(monkeypatch) -> None:
    node = _node(
        {"show ip route 10.9.9.0 255.255.255.0": "\n\n\n% Subnet not in table"},
        monkeypatch,
    )
    assert not validate.check_route_exists(node, "default", "10.9.9.0/24").passed


def test_collect_routes_per_vrf(tmp_path, monkeypatch) -> None:
    outputs = {cmd: cmd for cmd in CISCO_CSR1000V.show_commands}
    outputs["show vrf"] = SHOW_VRF
    outputs["show ip route vrf vrf1"] = "vrf1 routes"
    outputs["show ip route vrf vrf2"] = "vrf2 routes"
    outputs["show ip eigrp vrf vrf1 neighbors"] = "vrf1 neighbors"
    outputs["show ip eigrp vrf vrf2 neighbors"] = "vrf2 neighbors"
    node = _node(outputs, monkeypatch)

    result = collect_node(node, tmp_path)

    assert not result.errors
    node_dir = tmp_path / "r1"
    assert (node_dir / "show_vrf.txt").read_text() == SHOW_VRF
    assert (node_dir / "show_ip_route_vrf_vrf1.txt").read_text() == "vrf1 routes"
    assert (node_dir / "show_ip_route_vrf_vrf2.txt").read_text() == "vrf2 routes"
    for name in ("vrf1", "vrf2"):
        path = node_dir / f"show_ip_eigrp_vrf_{name}_neighbors.txt"
        assert path.read_text() == f"{name} neighbors"


def test_vrf_discovery_17_3() -> None:
    group = CISCO_CSR1000V.dynamic_command_groups[0]
    assert collector._parse_instance_names(SHOW_VRF_17_3, group) == [
        "clab-mgmt",
        "tenant",
    ]


def test_collect_no_vrfs(tmp_path, monkeypatch) -> None:
    outputs = {cmd: cmd for cmd in CISCO_CSR1000V.show_commands}
    outputs["show vrf"] = ""
    node = _node(outputs, monkeypatch)

    result = collect_node(node, tmp_path)

    assert not result.errors
    assert not list((tmp_path / "r1").glob("show_ip_route_vrf_*"))


# ROUTE_PRESENT edited to the EIGRP route of iosxe_eigrp_metric_weights,
# whose metric matches its show ip route.
ROUTE_EIGRP = """\
Routing entry for 10.255.0.2/32
  Known via "eigrp 1", distance 90, metric 133376, type internal
  Redistributing via eigrp 1
  Last update from 10.0.12.2 on GigabitEthernet2, 00:00:08 ago
  Routing Descriptor Blocks:
  * 10.0.12.2, from 10.0.12.2, 00:00:08 ago, via GigabitEthernet2
      Route metric is 133376, traffic share count is 1"""

# Two paths, in the layout of IOS-XE output with repair paths: only the
# first block is starred, and a repair path is not a next hop.
ROUTE_ECMP = """\
Routing entry for 10.255.0.2/32
  Known via "ospf 1", distance 110, metric 3, type intra area
  Last update from 10.0.21.2 on GigabitEthernet3, 00:00:14 ago
  Routing Descriptor Blocks:
  * 10.0.21.2, from 10.255.0.2, 00:00:14 ago, via GigabitEthernet3
      Route metric is 3, traffic share count is 1
      Repair Path: 10.0.31.2, via GigabitEthernet4
    10.0.12.2, from 10.255.0.2, 00:00:14 ago, via GigabitEthernet2
      Route metric is 3, traffic share count is 1"""

# A static route leaked from VRF red.
ROUTE_LEAKED = """\
Routing entry for 10.255.0.2/32
  Known via "static", distance 1, metric 0
  Routing Descriptor Blocks:
  * 10.0.12.2 (red)
      Route metric is 0, traffic share count is 1"""

ROUTE_CONNECTED = """\
Routing entry for 10.255.0.2/32
  Known via "connected", distance 0, metric 0 (connected, via interface)
  Routing Descriptor Blocks:
  * directly connected, via Loopback0
      Route metric is 0, traffic share count is 1"""

ROUTE_COMMAND = "show ip route 10.255.0.2 255.255.255.255"


@pytest.mark.parametrize(
    "output, next_hops, metric",
    [
        (ROUTE_EIGRP, ["10.0.12.2"], 133376),
        (ROUTE_EIGRP, ["10.0.12.2"], None),
        (ROUTE_ECMP, ["10.0.12.2", "10.0.21.2"], 3),
        (ROUTE_LEAKED, ["10.0.12.2"], 0),
        (ROUTE_CONNECTED, [], 0),
    ],
)
def test_validate_route_next_hops(monkeypatch, output, next_hops, metric) -> None:
    node = _node({ROUTE_COMMAND: output}, monkeypatch)
    result = validate.check_route_next_hops(
        node, "default", "10.255.0.2/32", next_hops, metric
    )
    assert result.passed, result.detail


@pytest.mark.parametrize(
    "next_hops, metric",
    [(["10.0.21.2"], None), (["10.0.12.2"], 130816)],
)
def test_validate_route_next_hops_mismatch(monkeypatch, next_hops, metric) -> None:
    node = _node({ROUTE_COMMAND: ROUTE_EIGRP}, monkeypatch)
    result = validate.check_route_next_hops(
        node, "default", "10.255.0.2/32", next_hops, metric
    )
    assert not result.passed
    assert result.detail == "10.255.0.2/32: via ['10.0.12.2'], metric 133376"


def test_validate_route_next_hops_no_route(monkeypatch) -> None:
    command = "show ip route vrf tenant 10.9.9.0 255.255.255.0"
    node = _node({command: "\n% Subnet not in table"}, monkeypatch)
    result = validate.check_route_next_hops(
        node, "tenant", "10.9.9.0/24", ["10.0.12.2"], None
    )
    assert not result.passed
    assert result.detail == "10.9.9.0/24: no route"
