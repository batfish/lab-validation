"""Package collected data into a lab-validation snapshot."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import yaml

from lab_builder.config import command_to_filename
from lab_builder.models import NodeInfo


def build_snapshot(
    name: str,
    nodes: list[NodeInfo],
    collected_dir: Path,
    snapshots_dir: Path,
    topology_file: Path | None = None,
) -> Path:
    """Build a lab-validation snapshot from collected data.

    Creates the standard directory structure:
        snapshots/<name>/
        ├── configs/<hostname>/show_configuration_|_display_set.txt
        ├── sonic_configs/<hostname>/{config_db.json,frr.conf}  (SONiC)
        ├── configs/<hostname>/<hostname>.cfg  (FRR, see frr_concatenated_config)
        ├── show/host_nos.txt
        ├── show/<hostname>/<show_command>.txt
        ├── batfish/layer1_topology.json  (if topology_file provided)
        └── validation/

    A lab whose ``checks.yaml``, next to the topology file, has
    ``configs_from_startup: true`` gives Batfish each node's startup config as
    written, and the device's collected running config goes to
    ``show/<hostname>/`` with the other show outputs. A lab needs this when
    what it tests is how the device applies commands that its running config
    never prints, such as ``no route-map NAME``.
    An FRR startup config is wrapped in the Cumulus concatenated format and
    written as ``<hostname>.cfg``.

    Returns the path to the created snapshot directory.
    """
    snapshot_dir = snapshots_dir / name
    configs_dir = snapshot_dir / "configs"
    show_dir = snapshot_dir / "show"
    validation_dir = snapshot_dir / "validation"

    for d in [configs_dir, show_dir, validation_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # Build host_nos.txt
    host_nos = {node.name: node.profile.name for node in nodes}
    (show_dir / "host_nos.txt").write_text(json.dumps(host_nos))
    print(f"Created host_nos.txt: {host_nos}")

    # None unless the lab asks for its startup configs.
    startup_configs = (
        _startup_configs(topology_file)
        if topology_file is not None and _configs_from_startup(topology_file)
        else None
    )

    for node in nodes:
        # Collected filename -> snapshot filename for this node's config files.
        if node.profile.config_files:
            config_files = {
                command_to_filename(cmd): dest
                for cmd, dest in node.profile.config_files.items()
            }
        else:
            config_filename = command_to_filename(node.profile.config_command)
            config_files = {config_filename: config_filename}

        src_node_dir = collected_dir / node.name
        if not src_node_dir.exists():
            print(f"Warning: no collected data for {node.name}")
            continue

        # Copy config files to <config_dir>/<hostname>/
        config_dir = node.profile.config_dir
        if startup_configs is not None:
            startup = startup_configs.get(node.name)
            if startup is None:
                raise ValueError(f"{node.name} has no startup-config in the topology")
            config_dest_dir = snapshot_dir / config_dir / node.name
            config_dest_dir.mkdir(parents=True, exist_ok=True)
            if node.profile.name == "frr":
                # Batfish reads FRR only in the Cumulus concatenated format.
                (config_dest_dir / f"{node.name}.cfg").write_text(
                    frr_concatenated_config(node.name, startup.read_text())
                )
            else:
                shutil.copy2(startup, config_dest_dir / startup.name)
            print(
                f"  {node.name}: startup config {startup.name} -> {config_dir}/{node.name}/"
            )
            # The running config is kept, with the show outputs.
            config_files = {}
        for src_name, dest_name in config_files.items():
            config_src = src_node_dir / src_name
            if config_src.exists():
                config_dest_dir = snapshot_dir / config_dir / node.name
                config_dest_dir.mkdir(parents=True, exist_ok=True)
                if node.profile.name == "frr":
                    running = config_src.read_bytes().decode("utf-8", "surrogateescape")
                    (config_dest_dir / f"{node.name}.cfg").write_bytes(
                        frr_concatenated_config(node.name, running).encode(
                            "utf-8", "surrogateescape"
                        )
                    )
                elif node.profile.name == "sros":
                    # An SR OS config names no host unless it sets `system name`,
                    # and Batfish then names the node after the file: keep the
                    # config as <node>.cfg, as the SR OS labs do.
                    shutil.copy2(config_src, config_dest_dir / f"{node.name}.cfg")
                else:
                    shutil.copy2(config_src, config_dest_dir / dest_name)
                print(f"  {node.name}: {src_name} -> {config_dir}/{node.name}/")

        # Copy show command outputs to show/<hostname>/
        show_node_dir = show_dir / node.name
        show_node_dir.mkdir(parents=True, exist_ok=True)

        for filepath in sorted(src_node_dir.iterdir()):
            if not filepath.is_file():
                continue
            # Skip the config files in the show directory
            if filepath.name in config_files:
                continue
            shutil.copy2(filepath, show_node_dir / filepath.name)

        file_count = len(list(show_node_dir.iterdir()))
        print(f"  {node.name}: {file_count} show files -> show/{node.name}/")

    # Generate layer1_topology.json from containerlab topology
    if topology_file is not None:
        _generate_layer1_topology(topology_file, nodes, snapshot_dir)

    print(f"Snapshot created at: {snapshot_dir}")
    return snapshot_dir


def _configs_from_startup(topology_file: Path) -> bool:
    """Whether the lab's checks.yaml sets ``configs_from_startup``."""
    checks_file = topology_file.parent / "checks.yaml"
    if not checks_file.is_file():
        return False
    checks = yaml.safe_load(checks_file.read_text()) or {}
    return checks.get("configs_from_startup") is True


def _startup_configs(topology_file: Path) -> dict[str, Path]:
    """Each node's startup-config file in a containerlab topology."""
    topology = yaml.safe_load(topology_file.read_text())
    result = {}
    for name, node in (topology.get("topology", {}).get("nodes") or {}).items():
        startup = (node or {}).get("startup-config")
        if startup:
            result[name] = (topology_file.parent / startup).resolve()
    return result


def frr_concatenated_config(hostname: str, running_config: str) -> str:
    """Wrap an FRR running config in Batfish's Cumulus concatenated format.

    Batfish has no format for a bare frr.conf. The concatenated format is the
    hostname, an /etc/network/interfaces section, a ports.conf section, and
    then frr.conf. The interfaces section declares lo and every interface the
    running config names, except the eth0 management port; the ports section
    is empty. vtysh's "Building configuration..." preamble is dropped, since
    Batfish starts the FRR section at the "frr version" line.
    """
    start = running_config.find("frr version")
    frr_conf = running_config[start:] if start >= 0 else running_config
    interfaces = [
        name
        for name in dict.fromkeys(re.findall(r"(?m)^interface (\S+)", frr_conf))
        if name not in ("lo", "eth0")
    ]
    lines = [
        hostname,
        "# This file describes the network interfaces",
        "auto lo",
        "iface lo inet loopback",
        "",
    ]
    for name in interfaces:
        lines += [f"auto {name}", f"iface {name}", ""]
    lines += ["# ports.conf --", frr_conf.rstrip("\n")]
    return "\n".join(lines) + "\n"


def _sros_endpoint_to_port(endpoint: str) -> str:
    """Convert a Nokia SR OS containerlab endpoint to its SR OS port name.

    SR-SIM datapath endpoints encode the SR OS port directly: the leading
    ``e`` is dropped and each ``-`` becomes ``/`` (install guide, Datapath
    interfaces). For example ``e1-1-c1-1`` -> ``1/1/c1/1`` and ``e1-2-3`` ->
    ``1/2/3``.
    """
    return endpoint[1:].replace("-", "/")


def _eth_to_vendor_interface(eth_name: str, node: NodeInfo) -> str:
    """Convert a containerlab link endpoint name to a vendor interface name.

    Most vendors use ``ethN`` endpoints that map to ``<prefix><offset+N-1>``.
    Nokia SR OS instead encodes the port in the endpoint itself (eL-M-cC-P).
    """
    if node.profile.name == "sros":
        return _sros_endpoint_to_port(eth_name)

    match = re.match(r"eth(\d+)", eth_name)
    if not match:
        return eth_name
    eth_num = int(match.group(1))
    vendor_num = (eth_num - 1) * node.profile.interface_stride + (
        node.profile.interface_offset
    )
    prefix = node.profile.interface_prefix
    return f"{prefix}{vendor_num}"


def asa_nameifs(config_text: str) -> dict[str, str]:
    """Map each ASA hardware interface to its ``nameif`` in a running config.

    Batfish names an ASA interface by its ``nameif`` (``inside``, ``outside``)
    rather than its hardware name (``GigabitEthernet0/0``), so layer-1 edges
    must use the ``nameif`` for Batfish to match them.
    """
    names: dict[str, str] = {}
    current: str | None = None
    for line in config_text.splitlines():
        m = re.match(r"interface (\S+)\s*$", line)
        if m:
            current = m.group(1)
            continue
        if not line.startswith(" "):
            current = None
            continue
        m = re.match(r" nameif (\S+)\s*$", line)
        if m and current is not None:
            names[current] = m.group(1)
    return names


def _batfish_interface_name(eth_name: str, node: NodeInfo, snapshot_dir: Path) -> str:
    """The name Batfish gives the interface behind a containerlab endpoint."""
    iface = _eth_to_vendor_interface(eth_name, node)
    if node.profile.name == "asa":
        config_file = (
            snapshot_dir
            / node.profile.config_dir
            / node.name
            / command_to_filename(node.profile.config_command)
        )
        if config_file.exists():
            return asa_nameifs(config_file.read_text()).get(iface, iface)
    return iface


def _generate_layer1_topology(
    topology_file: Path, nodes: list[NodeInfo], snapshot_dir: Path
) -> None:
    """Generate batfish/layer1_topology.json from containerlab topology links."""
    topo = yaml.safe_load(topology_file.read_text())
    links = topo.get("topology", {}).get("links", [])
    if not links:
        return

    nodes_by_name = {n.name: n for n in nodes}
    edges = []
    for link in links:
        endpoints = link.get("endpoints", [])
        if len(endpoints) != 2:
            continue
        parts = [ep.split(":", 1) for ep in endpoints]
        if any(len(p) != 2 for p in parts):
            continue
        node1_name, eth1 = parts[0]
        node2_name, eth2 = parts[1]
        node1 = nodes_by_name.get(node1_name)
        node2 = nodes_by_name.get(node2_name)
        if node1 is None or node2 is None:
            continue
        iface1 = _batfish_interface_name(eth1, node1, snapshot_dir)
        iface2 = _batfish_interface_name(eth2, node2, snapshot_dir)
        edges.append(
            {
                "node1": {"hostname": node1_name, "interfaceName": iface1},
                "node2": {"hostname": node2_name, "interfaceName": iface2},
            }
        )

    if edges:
        batfish_dir = snapshot_dir / "batfish"
        batfish_dir.mkdir(parents=True, exist_ok=True)
        l1_file = batfish_dir / "layer1_topology.json"
        l1_file.write_text(json.dumps({"edges": edges}, indent=4) + "\n")
        print(f"  Generated layer1_topology.json with {len(edges)} edges")
