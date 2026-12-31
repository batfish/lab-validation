"""Tests for the management addresses lab_builder deploy gives a lab's nodes."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from lab_builder import containerlab as clab

TOPOLOGY = """\
name: lab
topology:
  nodes:
    spine2:
      kind: arista_ceos
    leaf1:
      kind: arista_ceos
    spine1:
      kind: arista_ceos
    ce:
      kind: frr
  links:
    - endpoints: ["leaf1:eth1", "spine1:eth1"]
"""


class Host:
    """Stands in for containerlab and docker."""

    def __init__(self) -> None:
        self.containers: list[dict[str, Any]] = []
        self.commands: list[list[str]] = []
        self.deployed: dict[str, Any] = {}
        self.destroy_returncode = 0

    def run(
        self, command: Sequence[str], **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        args = list(command)
        self.commands.append(args)
        stdout, returncode = "", 0
        if args[1:3] == ["docker", "ps"]:
            stdout = "".join(f"{i}\n" for i in range(len(self.containers)))
        elif args[1:3] == ["docker", "inspect"]:
            stdout = json.dumps(self.containers)
        elif args[1:3] == ["containerlab", "deploy"]:
            path = Path(args[args.index("-t") + 1])
            self.deployed = {"path": path, **yaml.safe_load(path.read_text())}
        elif args[1:3] == ["containerlab", "inspect"]:
            stdout = "{}"
        elif args[1:3] == ["containerlab", "destroy"]:
            returncode = self.destroy_returncode
        return subprocess.CompletedProcess(args, returncode, stdout, "")

    def addresses(self) -> dict[str, tuple[str | None, str | None]]:
        nodes = self.deployed["topology"]["nodes"]
        return {
            name: ((node or {}).get("mgmt-ipv4"), (node or {}).get("mgmt-ipv6"))
            for name, node in nodes.items()
        }


def container(
    lab: str | None,
    node: str | None,
    ipv4: str = "",
    ipv6: str = "",
    requested_ipv4: str = "",
    root_node: str | None = None,
) -> dict[str, Any]:
    """The parts of a `docker inspect` entry that deploy reads."""
    labels = {
        "containerlab": lab,
        "clab-node-name": node,
        "clab-root-node-name": root_node,
    }
    return {
        "Config": {"Labels": {k: v for k, v in labels.items() if v}},
        "NetworkSettings": {
            "Networks": {
                "clab": {
                    "IPAddress": ipv4,
                    "GlobalIPv6Address": ipv6,
                    "IPAMConfig": (
                        {"IPv4Address": requested_ipv4} if requested_ipv4 else None
                    ),
                }
            }
        },
    }


@pytest.fixture()
def host(monkeypatch: pytest.MonkeyPatch) -> Host:
    host = Host()
    monkeypatch.setattr(clab.subprocess, "run", host.run)
    return host


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "topology.clab.yml"
    path.write_text(text)
    return path


def test_addresses_follow_node_names(tmp_path: Path, host: Host) -> None:
    topology = write(tmp_path, TOPOLOGY)

    clab.deploy(topology)

    assert host.addresses() == {
        "ce": ("172.20.20.2", "3fff:172:20:20::2"),
        "leaf1": ("172.20.20.3", "3fff:172:20:20::3"),
        "spine1": ("172.20.20.4", "3fff:172:20:20::4"),
        "spine2": ("172.20.20.5", "3fff:172:20:20::5"),
    }
    # The copy is beside the original, which is unchanged.
    assert host.deployed["path"] == tmp_path / "topology.clab.with-mgmt.yml"
    assert host.deployed["topology"]["links"] == [
        {"endpoints": ["leaf1:eth1", "spine1:eth1"]}
    ]
    assert topology.read_text() == TOPOLOGY


def test_set_addresses_are_kept(tmp_path: Path, host: Host) -> None:
    topology = write(
        tmp_path,
        """\
name: lab
topology:
  nodes:
    a:
      kind: frr
    b:
      kind: frr
      mgmt-ipv4: 172.20.20.2
    c:
      kind: frr
      mgmt-ipv6: 3fff:172:20:20:0:0:0:2
""",
    )

    clab.deploy(topology)

    assert host.addresses() == {
        "a": ("172.20.20.3", "3fff:172:20:20::3"),
        "b": ("172.20.20.2", "3fff:172:20:20::4"),
        "c": ("172.20.20.4", "3fff:172:20:20:0:0:0:2"),
    }


def test_nodes_without_a_management_address(tmp_path: Path, host: Host) -> None:
    topology = write(
        tmp_path,
        """\
name: lab
topology:
  defaults:
    kind: host
  kinds:
    linux:
      network-mode: none
    frr:
      group: isolated
  groups:
    bridges:
      kind: ovs-bridge
    isolated:
      network-mode: none
    shared:
      network-mode: container:a1
  nodes:
    a1:
      kind: arista_ceos
    a2:
    b1:
      kind: bridge
    b2:
      group: bridges
    c1:
      kind: ext-container
    d1:
      kind: linux
    d2:
      kind: frr
    d3:
      kind: arista_ceos
      group: shared
    d4:
      kind: arista_ceos
      network-mode: host
    z1:
      kind: arista_ceos
""",
    )

    clab.deploy(topology)

    assert {n: a for n, a in host.addresses().items() if a != (None, None)} == {
        "a1": ("172.20.20.2", "3fff:172:20:20::2"),
        "z1": ("172.20.20.3", "3fff:172:20:20::3"),
    }


def test_nodes_that_share_a_yaml_anchor(tmp_path: Path, host: Host) -> None:
    topology = write(
        tmp_path,
        """\
name: lab
topology:
  nodes:
    a: &router
      kind: frr
    b: *router
""",
    )

    clab.deploy(topology)

    assert [v4 for v4, _ in host.addresses().values()] == [
        "172.20.20.2",
        "172.20.20.3",
    ]


def test_addresses_in_use_are_passed_over(tmp_path: Path, host: Host) -> None:
    host.containers = [
        # Another lab, running.
        container("other", "ce", ipv4="172.20.20.2", ipv6="3fff:172:20:20::2"),
        # A stopped container that asked for an address.
        container(None, None, requested_ipv4="172.20.20.3"),
        # A node since renamed, which --reconfigure leaves alone.
        container("lab", "old-leaf", ipv4="172.20.20.4"),
        # Replaced by this deploy: a node, and an SR-SIM node's helper.
        container("lab", "ce", ipv4="172.20.20.5", ipv6="3fff:172:20:20::5"),
        container("lab", "leaf1-netns", ipv4="172.20.20.6", root_node="leaf1"),
    ]

    clab.deploy(write(tmp_path, TOPOLOGY))

    assert host.addresses() == {
        "ce": ("172.20.20.5", "3fff:172:20:20::3"),
        "leaf1": ("172.20.20.6", "3fff:172:20:20::4"),
        "spine1": ("172.20.20.7", "3fff:172:20:20::5"),
        "spine2": ("172.20.20.8", "3fff:172:20:20::6"),
    }


def test_topology_with_mgmt_section(tmp_path: Path, host: Host) -> None:
    topology = write(tmp_path, "mgmt:\n  ipv4-subnet: 172.10.10.0/24\n" + TOPOLOGY)

    clab.deploy(topology)

    assert host.deployed["path"] == topology
    assert list(tmp_path.iterdir()) == [topology]


def test_destroy_removes_the_copy(tmp_path: Path, host: Host) -> None:
    topology = write(tmp_path, TOPOLOGY)
    clab.deploy(topology)
    copy = host.deployed["path"]

    host.destroy_returncode = 1
    with pytest.raises(RuntimeError, match="containerlab destroy failed"):
        clab.destroy(topology)
    # containerlab reads the file it deployed, so a retry needs it.
    assert copy.exists()

    host.destroy_returncode = 0
    clab.destroy(topology)
    assert not copy.exists()
    assert topology.exists()
