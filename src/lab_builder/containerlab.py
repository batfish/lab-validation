"""Wrapper around containerlab CLI commands."""

from __future__ import annotations

import ipaddress
import json
import subprocess
import time
from pathlib import Path

import yaml

from lab_builder.config import get_profile
from lab_builder.models import NodeInfo

# containerlab's default management subnets. Each gateway is the first address.
MGMT_SUBNETS = {
    "mgmt-ipv4": ipaddress.ip_network("172.20.20.0/24"),
    "mgmt-ipv6": ipaddress.ip_network("3fff:172:20:20::/64"),
}

# Node kinds that containerlab gives no management address.
KINDS_WITHOUT_MGMT = {"bridge", "ovs-bridge", "host", "ext-container"}


def _addressed_copy_path(topology_file: Path) -> Path:
    # Not *.clab.yml, which containerlab takes for a topology of its own.
    return topology_file.with_name(f"{topology_file.stem}.with-mgmt.yml")


def _has_mgmt_address(topology: dict, name: str) -> bool:
    """Whether containerlab gives the node a management address.

    A setting comes from the node, its group, its kind, or the defaults,
    in that order.
    """
    node = topology["nodes"][name] or {}
    defaults = topology.get("defaults") or {}
    groups = topology.get("groups") or {}
    kinds = topology.get("kinds") or {}

    def group(group_name: str | None) -> dict:
        return groups.get(group_name) or {}

    kind_name = (
        node.get("kind")
        or group(node.get("group")).get("kind")
        or group(defaults.get("group")).get("kind")
        or defaults.get("kind")
    )
    kind = kinds.get(kind_name) or {}
    network_mode = (
        node.get("network-mode")
        or group(node.get("group") or kind.get("group") or defaults.get("group")).get(
            "network-mode"
        )
        or kind.get("network-mode")
        or defaults.get("network-mode")
        or ""
    )
    return (
        kind_name not in KINDS_WITHOUT_MGMT
        and network_mode not in ("host", "none")
        and not network_mode.startswith("container:")
    )


def _addresses_held_by_others(
    lab: str, nodes: set[str]
) -> set[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Return the addresses of the containers that deploying will not replace.

    A container of a node since renamed or removed counts: --reconfigure
    leaves it, and containerlab then says that the lab is already deployed.
    Were its address taken again, containerlab would report that instead.
    """

    def docker(*args: str) -> str:
        result = subprocess.run(
            ["sudo", "docker", *args], capture_output=True, text=True
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"docker {args[0]} failed (exit {result.returncode}):\n{result.stderr}"
            )
        return result.stdout

    ids = docker("ps", "--all", "--quiet").split()
    if not ids:
        return set()

    held = set()
    for container in json.loads(docker("inspect", *ids)):
        labels = container["Config"]["Labels"] or {}
        # An SR-SIM node with components holds its address on a helper
        # container, which names the node as its root.
        if labels.get("containerlab") == lab and (
            labels.get("clab-node-name") in nodes
            or labels.get("clab-root-node-name") in nodes
        ):
            continue
        for network in (container["NetworkSettings"]["Networks"] or {}).values():
            # A stopped container has only the addresses it asked for.
            requested = network.get("IPAMConfig") or {}
            for address in (
                network.get("IPAddress"),
                network.get("GlobalIPv6Address"),
                requested.get("IPv4Address"),
                requested.get("IPv6Address"),
            ):
                if address:
                    held.add(ipaddress.ip_address(address))
    return held


def _write_addressed_copy(topology_file: Path) -> Path:
    """Return the topology file to deploy, with every management address set.

    containerlab hands out addresses to the nodes without one in the order
    of a Go map, which differs from one deploy to the next. This stands in
    for the missing sort and can go once containerlab sorts. A topology with
    its own `mgmt:` section is deployed as it is.
    """
    data = yaml.safe_load(topology_file.read_text())
    if "mgmt" in data:
        return topology_file

    topology = data["topology"]
    nodes = topology["nodes"]
    names = sorted(name for name in nodes if _has_mgmt_address(topology, name))
    # Copies, as two nodes can be one object through a YAML alias.
    for name in names:
        nodes[name] = dict(nodes[name] or {})

    held = _addresses_held_by_others(data["name"], set(nodes))
    for key, subnet in MGMT_SUBNETS.items():
        taken = held | {subnet[1]}
        taken |= {
            ipaddress.ip_address(node[key])
            for node in nodes.values()
            if node and node.get(key)
        }
        free = (address for address in subnet.hosts() if address not in taken)
        for name in names:
            if not nodes[name].get(key):
                nodes[name][key] = str(next(free))

    copy = _addressed_copy_path(topology_file)
    copy.write_text(yaml.safe_dump(data, sort_keys=False))
    return copy


def deploy(topology_file: str | Path) -> list[NodeInfo]:
    """Deploy a containerlab topology and return discovered nodes."""
    topology_file = Path(topology_file)
    if not topology_file.exists():
        raise FileNotFoundError(f"Topology file not found: {topology_file}")

    deployed_file = _write_addressed_copy(topology_file)
    result = subprocess.run(
        ["sudo", "containerlab", "deploy", "-t", str(deployed_file), "--reconfigure"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"containerlab deploy failed (exit {result.returncode}):\n{result.stderr}"
        )
    print(result.stdout)

    return inspect(topology_file)


def inspect(topology_file: str | Path) -> list[NodeInfo]:
    """Inspect a running topology and return node information."""
    topology_file = Path(topology_file)

    result = subprocess.run(
        [
            "sudo",
            "containerlab",
            "inspect",
            "-t",
            str(topology_file),
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"containerlab inspect failed (exit {result.returncode}):\n{result.stderr}"
        )

    # containerlab prints log lines to stdout before the JSON
    stdout = result.stdout
    json_start = stdout.find("{")
    if json_start == -1:
        json_start = stdout.find("[")
    if json_start == -1:
        raise RuntimeError(f"No JSON found in containerlab inspect output:\n{stdout}")
    data = json.loads(stdout[json_start:])

    # Output format is {"lab_name": [containers...]} — flatten all values
    if isinstance(data, dict):
        containers = []
        for value in data.values():
            if isinstance(value, list):
                containers.extend(value)
            else:
                containers.append(value)
    else:
        containers = data

    nodes = []
    for container in containers:
        kind = container.get("kind", "")
        full_name = container.get("name", "")
        lab_name = container.get("lab_name", "")
        # containerlab names are "clab-<lab_name>-<node>"; strip the prefix
        prefix = f"clab-{lab_name}-" if lab_name else ""
        if prefix and full_name.startswith(prefix):
            short_name = full_name[len(prefix) :]
        else:
            short_name = full_name

        mgmt_ip = container.get("ipv4_address", "").split("/")[0]
        if not mgmt_ip:
            mgmt_ip = container.get("management_ipv4", "").split("/")[0]

        try:
            profile = get_profile(kind)
        except ValueError:
            print(f"Skipping unsupported node kind: {kind} ({full_name})")
            continue

        nodes.append(
            NodeInfo(
                name=short_name,
                kind=kind,
                profile=profile,
                management_ip=mgmt_ip,
            )
        )

    return nodes


def destroy(topology_file: str | Path) -> None:
    """Destroy a containerlab topology."""
    topology_file = Path(topology_file)

    result = subprocess.run(
        ["sudo", "containerlab", "destroy", "-t", str(topology_file), "--cleanup"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"containerlab destroy failed (exit {result.returncode}):\n{result.stderr}"
        )
    print(result.stdout)
    # containerlab's destroy reads the file it deployed, so the copy stays
    # until destroy succeeds.
    _addressed_copy_path(topology_file).unlink(missing_ok=True)


# Node kinds whose config a startup config cannot apply. A node of such a
# kind with no startup-config and a configs/<node>.cfg beside the topology
# has that file pushed after it boots.
POST_BOOT_CONFIG_KINDS = {"fortinet_fortigate"}


def post_boot_configs(topology_file: str | Path) -> dict[str, Path]:
    """Return each node's post-boot config file, by node name."""
    topology_file = Path(topology_file)
    data = yaml.safe_load(topology_file.read_text()) or {}
    topo = data.get("topology") or {}
    kinds = topo.get("kinds") or {}
    found: dict[str, Path] = {}
    for name, node in (topo.get("nodes") or {}).items():
        node = node or {}
        kind = node.get("kind")
        if kind not in POST_BOOT_CONFIG_KINDS:
            continue
        if node.get("startup-config") or (kinds.get(kind) or {}).get("startup-config"):
            continue
        path = topology_file.parent / "configs" / f"{name}.cfg"
        if path.is_file():
            found[name] = path
    return found


def wait_for_healthy(topology_file: str | Path, node: str, timeout: int) -> None:
    """Wait until a node's container reports healthy, when it has a health check.

    A vrnetlab node (e.g. FortiGate, N9Kv) accepts SSH before its bootstrap
    is done; its container turns healthy once it is.
    """
    data = yaml.safe_load(Path(topology_file).read_text()) or {}
    container = f"clab-{data.get('name')}-{node}"
    deadline = time.monotonic() + timeout
    while True:
        result = subprocess.run(
            [
                "sudo",
                "docker",
                "inspect",
                "--format",
                "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.State.Status}}",
                container,
            ],
            capture_output=True,
            text=True,
        )
        health, _, state = result.stdout.strip().partition(" ")
        if result.returncode == 0 and health in ("healthy", "none"):
            return
        if result.returncode == 0 and state not in ("running", "created", "restarting"):
            raise RuntimeError(f"{node}: container is {state} before it was healthy")
        if time.monotonic() > deadline:
            raise RuntimeError(f"{node}: not healthy after {timeout}s ({health})")
        time.sleep(10)
