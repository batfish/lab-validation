"""Tests for lab_builder.snapshot, focused on layer1_topology generation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lab_builder.config import (
    ARISTA_CEOS,
    CISCO_ASAV,
    FRR,
    NOKIA_SRSIM,
    SONIC_VM,
    VJUNOS_ROUTER,
    command_to_filename,
)
from lab_builder.models import NodeInfo
from lab_builder.snapshot import (
    _eth_to_vendor_interface,
    _generate_layer1_topology,
    asa_nameifs,
    build_snapshot,
    frr_concatenated_config,
)


@pytest.fixture()
def arista_node() -> NodeInfo:
    return NodeInfo(
        name="r1", kind="arista_ceos", profile=ARISTA_CEOS, management_ip="1.2.3.4"
    )


@pytest.fixture()
def junos_node() -> NodeInfo:
    return NodeInfo(
        name="r2",
        kind="juniper_vjunosrouter",
        profile=VJUNOS_ROUTER,
        management_ip="1.2.3.5",
    )


@pytest.fixture()
def sros_node() -> NodeInfo:
    return NodeInfo(
        name="r2",
        kind="nokia_srsim",
        profile=NOKIA_SRSIM,
        management_ip="1.2.3.6",
    )


@pytest.fixture()
def sonic_node() -> NodeInfo:
    return NodeInfo(
        name="s1", kind="sonic-vm", profile=SONIC_VM, management_ip="1.2.3.7"
    )


class TestEthToVendorInterface:
    def test_arista_eth1(self, arista_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("eth1", arista_node) == "Ethernet1"

    def test_arista_eth3(self, arista_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("eth3", arista_node) == "Ethernet3"

    def test_junos_eth1(self, junos_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("eth1", junos_node) == "ge-0/0/0"

    def test_junos_eth3(self, junos_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("eth3", junos_node) == "ge-0/0/2"

    def test_sros_connector_port(self, sros_node: NodeInfo) -> None:
        # e1-1-c1-1 -> SR OS port 1/1/c1/1 (card1, mda1, connector1, port1)
        assert _eth_to_vendor_interface("e1-1-c1-1", sros_node) == "1/1/c1/1"

    def test_sros_card_mda_port(self, sros_node: NodeInfo) -> None:
        # e1-2-3 -> SR OS port 1/2/3 (card1, mda2, port3)
        assert _eth_to_vendor_interface("e1-2-3", sros_node) == "1/2/3"

    def test_sros_second_card(self, sros_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("e2-2-c3-4", sros_node) == "2/2/c3/4"

    def test_sonic_eth1(self, sonic_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("eth1", sonic_node) == "Ethernet0"

    def test_sonic_eth3(self, sonic_node: NodeInfo) -> None:
        # sonic-vm front-panel ports are numbered in lanes of 4.
        assert _eth_to_vendor_interface("eth3", sonic_node) == "Ethernet8"

    def test_passthrough(self, arista_node: NodeInfo) -> None:
        assert _eth_to_vendor_interface("Loopback0", arista_node) == "Loopback0"


def _arista_nodes(*names: str) -> list[NodeInfo]:
    return [
        NodeInfo(
            name=name, kind="arista_ceos", profile=ARISTA_CEOS, management_ip="1.2.3.4"
        )
        for name in names
    ]


def _layer1_edges(snapshot_dir: Path) -> list[tuple[str, str, str, str]]:
    l1 = json.loads((snapshot_dir / "batfish" / "layer1_topology.json").read_text())
    return [
        (
            e["node1"]["hostname"],
            e["node1"]["interfaceName"],
            e["node2"]["hostname"],
            e["node2"]["interfaceName"],
        )
        for e in l1["edges"]
    ]


BRIDGED_LAN_TOPOLOGY = """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    r2:
      kind: arista_ceos
    r3:
      kind: arista_ceos
    sw:
      kind: linux
      exec:
        - ip link add br0 type bridge mcast_snooping 0 stp_state 0
        - ip link set eth1 master br0
        - ip link set eth2 master br0
        - ip link set eth3 master br0
        - ip link set br0 up
  links:
    - endpoints: ["r1:eth1", "sw:eth1"]
    - endpoints: ["r2:eth1", "sw:eth2"]
    - endpoints: ["r3:eth1", "sw:eth3"]
"""


class TestGenerateLayer1Topology:
    def test_basic(self, tmp_path: Path, arista_node: NodeInfo) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
      image: ceos:4.36.0.1F
    r2:
      kind: arista_ceos
      image: ceos:4.36.0.1F
  links:
    - endpoints: ["r1:eth1", "r2:eth1"]
"""
        )
        r2 = NodeInfo(
            name="r2", kind="arista_ceos", profile=ARISTA_CEOS, management_ip="1.2.3.5"
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, [arista_node, r2], snapshot_dir)

        l1 = json.loads((snapshot_dir / "batfish" / "layer1_topology.json").read_text())
        assert len(l1["edges"]) == 1
        edge = l1["edges"][0]
        assert edge["node1"] == {"hostname": "r1", "interfaceName": "Ethernet1"}
        assert edge["node2"] == {"hostname": "r2", "interfaceName": "Ethernet1"}

    def test_mixed_vendors(
        self, tmp_path: Path, arista_node: NodeInfo, junos_node: NodeInfo
    ) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    r2:
      kind: juniper_vjunosrouter
  links:
    - endpoints: ["r1:eth1", "r2:eth1"]
    - endpoints: ["r1:eth2", "r2:eth2"]
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, [arista_node, junos_node], snapshot_dir)

        l1 = json.loads((snapshot_dir / "batfish" / "layer1_topology.json").read_text())
        assert len(l1["edges"]) == 2
        assert l1["edges"][0]["node1"]["interfaceName"] == "Ethernet1"
        assert l1["edges"][0]["node2"]["interfaceName"] == "ge-0/0/0"
        assert l1["edges"][1]["node1"]["interfaceName"] == "Ethernet2"
        assert l1["edges"][1]["node2"]["interfaceName"] == "ge-0/0/1"

    def test_sros_arista_mixed(
        self, tmp_path: Path, arista_node: NodeInfo, sros_node: NodeInfo
    ) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    r2:
      kind: nokia_srsim
  links:
    - endpoints: ["r1:eth1", "r2:e1-1-c1-1"]
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, [arista_node, sros_node], snapshot_dir)

        l1 = json.loads((snapshot_dir / "batfish" / "layer1_topology.json").read_text())
        assert len(l1["edges"]) == 1
        edge = l1["edges"][0]
        assert edge["node1"] == {"hostname": "r1", "interfaceName": "Ethernet1"}
        assert edge["node2"] == {"hostname": "r2", "interfaceName": "1/1/c1/1"}

    def test_bridged_lan(self, tmp_path: Path) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(BRIDGED_LAN_TOPOLOGY)
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, _arista_nodes("r1", "r2", "r3"), snapshot_dir)

        assert _layer1_edges(snapshot_dir) == [
            ("r1", "Ethernet1", "r2", "Ethernet1"),
            ("r1", "Ethernet1", "r3", "Ethernet1"),
            ("r2", "Ethernet1", "r3", "Ethernet1"),
        ]

    def test_bridged_lan_with_direct_link(self, tmp_path: Path) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            BRIDGED_LAN_TOPOLOGY + '    - endpoints: ["r2:eth2", "r3:eth2"]\n'
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, _arista_nodes("r1", "r2", "r3"), snapshot_dir)

        assert _layer1_edges(snapshot_dir) == [
            ("r2", "Ethernet2", "r3", "Ethernet2"),
            ("r1", "Ethernet1", "r2", "Ethernet1"),
            ("r1", "Ethernet1", "r3", "Ethernet1"),
            ("r2", "Ethernet1", "r3", "Ethernet1"),
        ]

    def test_separate_bridges_on_one_node(self, tmp_path: Path) -> None:
        # sw has no kind of its own, and takes linux from the defaults.
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  defaults:
    kind: linux
  nodes:
    r1:
      kind: arista_ceos
    r2:
      kind: arista_ceos
    r3:
      kind: arista_ceos
    r4:
      kind: arista_ceos
    sw:
      exec:
        - ip link add name br0 type bridge
        - ip link add name br1 type bridge
        - ip link set dev eth1 master br0
        - ip link set dev eth2 master br0
        - ip link set dev eth3 master br1
        - ip link set dev eth4 master br1
  links:
    - endpoints: ["r1:eth1", "sw:eth1"]
    - endpoints: ["sw:eth2", "r2:eth1"]
    - endpoints: ["r3:eth1", "sw:eth3"]
    - endpoints: ["r4:eth1", "sw:eth4"]
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        nodes = _arista_nodes("r1", "r2", "r3", "r4")
        _generate_layer1_topology(topo, nodes, snapshot_dir)

        assert _layer1_edges(snapshot_dir) == [
            ("r1", "Ethernet1", "r2", "Ethernet1"),
            ("r3", "Ethernet1", "r4", "Ethernet1"),
        ]

    def test_bonded_host(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    r2:
      kind: arista_ceos
    host:
      kind: linux
      exec:
        - ip link add bond0 type bond mode balance-rr
        - ip link set eth1 master bond0
        - ip link set eth2 master bond0
  links:
    - endpoints: ["r1:eth1", "host:eth1"]
    - endpoints: ["r2:eth1", "host:eth2"]
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, _arista_nodes("r1", "r2"), snapshot_dir)

        assert not (snapshot_dir / "batfish" / "layer1_topology.json").exists()
        assert capsys.readouterr().out == (
            "  No layer-1 edges written for host: a linux node linked to r1, r2 "
            "that is not read as a bridge\n"
        )

    def test_host_on_one_router(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    host:
      kind: linux
  links:
    - endpoints: ["r1:eth1", "host:eth1"]
    - endpoints: ["r1:eth2", "host:eth2"]
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, _arista_nodes("r1"), snapshot_dir)

        assert not (snapshot_dir / "batfish" / "layer1_topology.json").exists()
        assert capsys.readouterr().out == ""

    def test_no_links(self, tmp_path: Path, arista_node: NodeInfo) -> None:
        topo = tmp_path / "topology.clab.yml"
        topo.write_text(
            """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
"""
        )
        snapshot_dir = tmp_path / "snapshot"
        snapshot_dir.mkdir()
        _generate_layer1_topology(topo, [arista_node], snapshot_dir)
        assert not (snapshot_dir / "batfish" / "layer1_topology.json").exists()


class TestBuildSnapshot:
    def test_sonic_configs_layout(
        self, tmp_path: Path, sonic_node: NodeInfo, junos_node: NodeInfo
    ) -> None:
        collected = tmp_path / "collected"
        sonic_dir = collected / "s1"
        sonic_dir.mkdir(parents=True)
        for command in SONIC_VM.config_files:
            (sonic_dir / command_to_filename(command)).write_text(command)
        (sonic_dir / "show_version.txt").write_text("version")
        junos_dir = collected / "r2"
        junos_dir.mkdir()
        junos_config = command_to_filename(VJUNOS_ROUTER.config_command)
        (junos_dir / junos_config).write_text("set system host-name r2")

        snapshot = build_snapshot(
            "lab", [sonic_node, junos_node], collected, tmp_path / "snapshots"
        )

        sonic_configs = snapshot / "sonic_configs" / "s1"
        assert sorted(p.name for p in sonic_configs.iterdir()) == [
            "config_db.json",
            "frr.conf",
        ]
        assert not (snapshot / "configs" / "s1").exists()
        assert [p.name for p in (snapshot / "show" / "s1").iterdir()] == [
            "show_version.txt"
        ]
        assert (snapshot / "configs" / "r2" / junos_config).exists()
        host_nos = json.loads((snapshot / "show" / "host_nos.txt").read_text())
        assert host_nos == {"s1": "sonic", "r2": "junos"}

    def test_configs_from_startup(self, tmp_path: Path, arista_node: NodeInfo) -> None:
        lab = tmp_path / "lab"
        (lab / "configs").mkdir(parents=True)
        startup = "hostname r1\nroute-map FOO permit 10\nno route-map FOO\n"
        (lab / "configs" / "r1.cfg").write_text(startup)
        topology = lab / "topology.clab.yml"
        topology.write_text(
            "name: t\ntopology:\n  nodes:\n    r1:\n      kind: arista_ceos\n"
            "      startup-config: configs/r1.cfg\n"
        )
        (lab / "checks.yaml").write_text("configs_from_startup: true\nchecks: []\n")
        collected = tmp_path / "collected"
        node_dir = collected / "r1"
        node_dir.mkdir(parents=True)
        running = command_to_filename(ARISTA_CEOS.config_command)
        (node_dir / running).write_text("hostname r1\n")
        (node_dir / "show_version.txt").write_text("version")

        snapshot = build_snapshot(
            "lab",
            [arista_node],
            collected,
            tmp_path / "snapshots",
            topology_file=topology,
        )

        configs = snapshot / "configs" / "r1"
        assert [p.name for p in configs.iterdir()] == ["r1.cfg"]
        assert (configs / "r1.cfg").read_text() == startup
        assert sorted(p.name for p in (snapshot / "show" / "r1").iterdir()) == sorted(
            [running, "show_version.txt"]
        )


# vtysh -c 'show running-config' on an FRR 10 containerlab node.
FRR_RUNNING_CONFIG = """\
Building configuration...

Current configuration:
!
frr version 10.7.1
frr defaults traditional
hostname r0
!
interface eth1
 ip address 10.0.1.0/31
 ip ospf area 0
exit
!
interface eth2
 ip address 10.0.2.0/31
 ip ospf area 0
exit
!
interface lo
 ip address 10.255.0.10/32
 ip ospf area 0
exit
!
router ospf
 ospf router-id 10.255.0.10
exit
!
end
"""


class TestFrrConcatenatedConfig:
    def test_wraps_running_config(self) -> None:
        assert frr_concatenated_config("r0", FRR_RUNNING_CONFIG) == (
            "r0\n"
            "# This file describes the network interfaces\n"
            "auto lo\n"
            "iface lo inet loopback\n"
            "\n"
            "auto eth1\n"
            "iface eth1\n"
            "\n"
            "auto eth2\n"
            "iface eth2\n"
            "\n"
            "# ports.conf --\n"
            + FRR_RUNNING_CONFIG[FRR_RUNNING_CONFIG.index("frr version") :]
        )

    def test_skips_management_port(self) -> None:
        config = "frr version 10.7.1\ninterface eth0\nexit\ninterface eth1\nexit\n"
        wrapped = frr_concatenated_config("r0", config)
        assert "auto eth1\n" in wrapped
        assert "auto eth0" not in wrapped

    def test_build_snapshot_writes_cfg(self, tmp_path: Path) -> None:
        node = NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.8")
        collected = tmp_path / "collected"
        node_dir = collected / "r0"
        node_dir.mkdir(parents=True)
        (node_dir / command_to_filename(FRR.config_command)).write_text(
            FRR_RUNNING_CONFIG
        )
        (node_dir / "vtysh_-c_'show_version'.txt").write_text("FRRouting 10.7.1")

        snapshot = build_snapshot("lab", [node], collected, tmp_path / "snapshots")

        assert [p.name for p in (snapshot / "configs" / "r0").iterdir()] == ["r0.cfg"]
        cfg = (snapshot / "configs" / "r0" / "r0.cfg").read_text()
        assert cfg == frr_concatenated_config("r0", FRR_RUNNING_CONFIG)
        assert [p.name for p in (snapshot / "show" / "r0").iterdir()] == [
            "vtysh_-c_'show_version'.txt"
        ]
        host_nos = json.loads((snapshot / "show" / "host_nos.txt").read_text())
        assert host_nos == {"r0": "frr"}

    def test_build_snapshot_keeps_bytes_that_are_not_utf8(self, tmp_path: Path) -> None:
        node = NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.8")
        node_dir = tmp_path / "collected" / "r0"
        node_dir.mkdir(parents=True)
        (node_dir / command_to_filename(FRR.config_command)).write_bytes(
            b"frr version 10.7.1\ninterface eth1\n description \xe2\nexit\n"
        )

        snapshot = build_snapshot(
            "lab", [node], tmp_path / "collected", tmp_path / "snapshots"
        )

        cfg = (snapshot / "configs" / "r0" / "r0.cfg").read_bytes()
        assert b" description \xe2\n" in cfg

    def test_build_snapshot_wraps_startup_config(self, tmp_path: Path) -> None:
        node = NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.8")
        lab = tmp_path / "lab"
        (lab / "configs").mkdir(parents=True)
        startup = (
            "frr version 10.7.1\n"
            "ip route 192.0.2.1/32 Null0\n"
            "ip route 192.0.2.1/32 Null0 250\n"
            "interface eth1\n"
            " ip address 10.0.12.0/31\n"
        )
        (lab / "configs" / "r0.conf").write_text(startup)
        topology = lab / "topology.clab.yml"
        topology.write_text(
            "name: t\ntopology:\n  nodes:\n    r0:\n      kind: frr\n"
            "      startup-config: configs/r0.conf\n"
        )
        (lab / "checks.yaml").write_text("configs_from_startup: true\nchecks: []\n")
        collected = tmp_path / "collected"
        node_dir = collected / "r0"
        node_dir.mkdir(parents=True)
        running = command_to_filename(FRR.config_command)
        (node_dir / running).write_text(FRR_RUNNING_CONFIG)

        snapshot = build_snapshot(
            "lab", [node], collected, tmp_path / "snapshots", topology_file=topology
        )

        configs = snapshot / "configs" / "r0"
        assert [p.name for p in configs.iterdir()] == ["r0.cfg"]
        assert (configs / "r0.cfg").read_text() == frr_concatenated_config(
            "r0", startup
        )
        assert [p.name for p in (snapshot / "show" / "r0").iterdir()] == [running]

    def test_kernel_links_declare_vrfs_and_l3_vni(self) -> None:
        links = json.dumps(
            [
                {"ifname": "lo"},
                {"ifname": "eth0", "linkinfo": {"info_kind": "veth"}},
                {"ifname": "BLUE", "linkinfo": {"info_kind": "vrf"}},
                {
                    "ifname": "bridge",
                    "linkinfo": {
                        "info_kind": "bridge",
                        "info_data": {"vlan_filtering": 1},
                    },
                },
                {
                    "ifname": "vxlan104001",
                    "master": "bridge",
                    "linkinfo": {
                        "info_kind": "vxlan",
                        "info_data": {"id": 104001, "local": "10.255.0.1"},
                    },
                },
                {"ifname": "eth1", "linkinfo": {"info_kind": "veth"}},
                {"ifname": "eth2", "master": "BLUE", "linkinfo": {"info_kind": "veth"}},
                {
                    "ifname": "vlan4001",
                    "link": "bridge",
                    "master": "BLUE",
                    "linkinfo": {"info_kind": "vlan", "info_data": {"id": 4001}},
                },
            ]
        )
        vlans = json.dumps(
            [
                {
                    "ifname": "bridge",
                    "vlans": [
                        {"vlan": 1, "flags": ["PVID", "Egress Untagged"]},
                        {"vlan": 4001},
                    ],
                },
                {
                    "ifname": "vxlan104001",
                    "vlans": [{"vlan": 4001, "flags": ["PVID", "Egress Untagged"]}],
                },
            ]
        )
        config = "frr version 10.7.1\ninterface eth1\n ip address 10.0.12.0/31\nexit\n"
        assert frr_concatenated_config("r0", config, links, vlans) == (
            "r0\n"
            "# This file describes the network interfaces\n"
            "auto lo\n"
            "iface lo inet loopback\n"
            "\n"
            "auto eth1\n"
            "iface eth1\n"
            "\n"
            "auto BLUE\n"
            "iface BLUE\n"
            "    vrf-table auto\n"
            "\n"
            "auto bridge\n"
            "iface bridge\n"
            "    bridge-ports vxlan104001\n"
            "    bridge-vids 4001\n"
            "    bridge-vlan-aware yes\n"
            "\n"
            "auto vxlan104001\n"
            "iface vxlan104001\n"
            "    vxlan-id 104001\n"
            "    vxlan-local-tunnelip 10.255.0.1\n"
            "    bridge-access 4001\n"
            "\n"
            "auto eth2\n"
            "iface eth2\n"
            "    vrf BLUE\n"
            "\n"
            "auto vlan4001\n"
            "iface vlan4001\n"
            "    vlan-id 4001\n"
            "    vlan-raw-device bridge\n"
            "    vrf BLUE\n"
            "\n"
            "# ports.conf --\n" + config
        )

    def test_build_snapshot_reads_collected_kernel_links(self, tmp_path: Path) -> None:
        node = NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.8")
        node_dir = tmp_path / "collected" / "r0"
        node_dir.mkdir(parents=True)
        (node_dir / command_to_filename(FRR.config_command)).write_text(
            FRR_RUNNING_CONFIG
        )
        links = json.dumps([{"ifname": "BLUE", "linkinfo": {"info_kind": "vrf"}}])
        (node_dir / command_to_filename("ip -d -j link show")).write_text(links)

        snapshot = build_snapshot(
            "lab", [node], tmp_path / "collected", tmp_path / "snapshots"
        )

        cfg = (snapshot / "configs" / "r0" / "r0.cfg").read_text()
        assert cfg == frr_concatenated_config("r0", FRR_RUNNING_CONFIG, links, None)
        assert "iface BLUE\n    vrf-table auto\n" in cfg

    def test_eth_maps_to_itself(self) -> None:
        node = NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.8")
        assert _eth_to_vendor_interface("eth2", node) == "eth2"


ASA_RUNNING_CONFIG = """\
interface GigabitEthernet0/0
 nameif outside
 security-level 0
 ip address 10.0.1.1 255.255.255.252
!
interface GigabitEthernet0/1
 shutdown
 no nameif
!
access-list A extended permit ip any any
"""


def test_asa_nameifs() -> None:
    assert asa_nameifs(ASA_RUNNING_CONFIG) == {"GigabitEthernet0/0": "outside"}


def test_layer1_topology_uses_asa_nameif(tmp_path: Path, arista_node: NodeInfo) -> None:
    topo = tmp_path / "topology.clab.yml"
    topo.write_text(
        """
name: test
topology:
  nodes:
    r1:
      kind: arista_ceos
    fw:
      kind: cisco_asav
  links:
    - endpoints: ["r1:eth1", "fw:eth1"]
    - endpoints: ["r1:eth2", "fw:eth2"]
"""
    )
    fw = NodeInfo(
        name="fw", kind="cisco_asav", profile=CISCO_ASAV, management_ip="1.2.3.6"
    )
    snapshot_dir = tmp_path / "snapshot"
    config_dir = snapshot_dir / "configs" / "fw"
    config_dir.mkdir(parents=True)
    (config_dir / command_to_filename(CISCO_ASAV.config_command)).write_text(
        ASA_RUNNING_CONFIG
    )
    _generate_layer1_topology(topo, [arista_node, fw], snapshot_dir)

    l1 = json.loads((snapshot_dir / "batfish" / "layer1_topology.json").read_text())
    # eth1 is GigabitEthernet0/0, which has a nameif; eth2 is GigabitEthernet0/1,
    # which has none and keeps its hardware name.
    assert [e["node2"] for e in l1["edges"]] == [
        {"hostname": "fw", "interfaceName": "outside"},
        {"hostname": "fw", "interfaceName": "GigabitEthernet0/1"},
    ]


def test_build_snapshot_names_sros_config_after_node(
    tmp_path: Path, sros_node: NodeInfo
) -> None:
    # An SR OS config without `system name` names no host, so Batfish takes the
    # node's name from the file: it must be <node>.cfg.
    collected = tmp_path / "collected"
    node_dir = collected / sros_node.name
    node_dir.mkdir(parents=True)
    config_name = command_to_filename(sros_node.profile.config_command)
    (node_dir / config_name).write_text("configure {\n}\n")
    (node_dir / "show_version.txt").write_text("TiMOS-B-26.3.R1")

    snapshot = build_snapshot("lab", [sros_node], collected, tmp_path / "snapshots")

    config_dir = snapshot / "configs" / sros_node.name
    assert [p.name for p in config_dir.iterdir()] == [f"{sros_node.name}.cfg"]
    assert (config_dir / f"{sros_node.name}.cfg").read_text() == "configure {\n}\n"
    assert [p.name for p in (snapshot / "show" / sros_node.name).iterdir()] == [
        "show_version.txt"
    ]
