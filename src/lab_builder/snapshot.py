"""Package collected data into a lab-validation snapshot."""

from __future__ import annotations

import json
import re
import shutil
from itertools import combinations
from pathlib import Path

import yaml

from lab_builder.config import command_to_filename
from lab_builder.models import NodeInfo

# The kernel links and bridge VLANs of an FRR node, which a lab that needs
# them (VRFs, VXLAN devices) names under `collect:` in its checks.yaml, and
# frr_concatenated_config writes into the snapshot's interfaces section.
FRR_LINKS_COMMAND = "ip -d -j link show"
FRR_BRIDGE_VLANS_COMMAND = "bridge -j vlan show"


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
                    frr_concatenated_config(
                        node.name, startup.read_text(), **_frr_kernel(src_node_dir)
                    )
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
                        frr_concatenated_config(
                            node.name, running, **_frr_kernel(src_node_dir)
                        ).encode("utf-8", "surrogateescape")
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


def _frr_kernel(node_dir: Path) -> dict[str, str | None]:
    """The collected kernel link and bridge VLAN JSON of an FRR node, if any."""
    result: dict[str, str | None] = {}
    for key, command in (
        ("links_json", FRR_LINKS_COMMAND),
        ("bridge_vlans_json", FRR_BRIDGE_VLANS_COMMAND),
    ):
        collected = node_dir / command_to_filename(command)
        result[key] = collected.read_text() if collected.is_file() else None
    return result


def _frr_kernel_stanzas(
    links_json: str, bridge_vlans_json: str | None
) -> dict[str, list[str]]:
    """Interfaces-section lines for each kernel link, from `ip -d -j link show`.

    The running config of FRR does not print what the kernel holds: its VRFs,
    its bridges, its VXLAN and VLAN devices, and the VRF each interface is in.
    Batfish reads them, as on Cumulus Linux, from /etc/network/interfaces: a
    VRF is `vrf-table auto`, an interface in a VRF has `vrf <name>`, a VXLAN
    device has `vxlan-id` and `vxlan-local-tunnelip`, and its access VLAN,
    the one PVID of the port in `bridge -j vlan show`, is `bridge-access`. A
    VLAN device has `vlan-id` and `vlan-raw-device`; a VLAN-aware bridge has
    `bridge-vlan-aware yes`, its ports and the VLANs it is a member of
    (`bridge-vids`, all but its own PVID).
    """
    links = json.loads(links_json)
    vlans: dict[str, list[dict]] = {}
    if bridge_vlans_json and bridge_vlans_json.strip():
        vlans = {e["ifname"]: e.get("vlans", []) for e in json.loads(bridge_vlans_json)}
    kinds = {
        link["ifname"]: (link.get("linkinfo") or {}).get("info_kind") for link in links
    }
    stanzas: dict[str, list[str]] = {}
    for link in links:
        name = link["ifname"]
        if name in ("lo", "eth0"):
            continue
        info = link.get("linkinfo") or {}
        data = info.get("info_data") or {}
        kind = info.get("info_kind")
        lines: list[str] = []
        if kind == "vrf":
            lines.append("vrf-table auto")
        elif kind == "bridge":
            ports = [m["ifname"] for m in links if m.get("master") == name]
            if ports:
                lines.append("bridge-ports " + " ".join(ports))
            vids = [
                str(v["vlan"])
                for v in vlans.get(name, [])
                if "PVID" not in v.get("flags", [])
            ]
            if vids:
                lines.append("bridge-vids " + " ".join(vids))
            if data.get("vlan_filtering") == 1:
                lines.append("bridge-vlan-aware yes")
        elif kind == "vxlan":
            lines.append(f"vxlan-id {data['id']}")
            if data.get("local"):
                lines.append(f"vxlan-local-tunnelip {data['local']}")
        elif kind == "vlan":
            lines.append(f"vlan-id {data['id']}")
            if link.get("link"):
                lines.append(f"vlan-raw-device {link['link']}")
        master = link.get("master")
        if master and kinds.get(master) == "vrf":
            lines.append(f"vrf {master}")
        if master and kinds.get(master) == "bridge":
            pvids = [
                v["vlan"] for v in vlans.get(name, []) if "PVID" in v.get("flags", [])
            ]
            if len(pvids) == 1:
                lines.append(f"bridge-access {pvids[0]}")
        stanzas[name] = lines
    return stanzas


def frr_concatenated_config(
    hostname: str,
    running_config: str,
    links_json: str | None = None,
    bridge_vlans_json: str | None = None,
) -> str:
    """Wrap an FRR running config in Batfish's Cumulus concatenated format.

    Batfish has no format for a bare frr.conf. The concatenated format is the
    hostname, an /etc/network/interfaces section, a ports.conf section, and
    then frr.conf. The interfaces section declares lo and every interface the
    running config names, except the eth0 management port; the ports section
    is empty. vtysh's "Building configuration..." preamble is dropped, since
    Batfish starts the FRR section at the "frr version" line.

    When the node's `ip -d -j link show` (and `bridge -j vlan show`) were
    collected, the interfaces section also declares every kernel link and
    what _frr_kernel_stanzas reads from them, such as the VRFs and the
    VXLAN devices that give a VRF its L3 VNI.
    """
    start = running_config.find("frr version")
    frr_conf = running_config[start:] if start >= 0 else running_config
    interfaces = [
        name
        for name in dict.fromkeys(re.findall(r"(?m)^interface (\S+)", frr_conf))
        if name not in ("lo", "eth0")
    ]
    kernel = _frr_kernel_stanzas(links_json, bridge_vlans_json) if links_json else {}
    lines = [
        hostname,
        "# This file describes the network interfaces",
        "auto lo",
        "iface lo inet loopback",
        "",
    ]
    for name in dict.fromkeys(interfaces + list(kernel)):
        lines += [f"auto {name}", f"iface {name}"]
        lines += [f"    {line}" for line in kernel.get(name, [])]
        lines.append("")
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


def _bridges(exec_lines: list[str]) -> list[set[str]]:
    """The ports of each Linux bridge that a node's ``ip link`` lines set up.

    A port's ``master`` can also be a bond or a VRF, so only a device added
    with ``type bridge`` counts.
    """
    bridges: dict[str, set[str]] = {}
    for line in exec_lines:
        words = line.split()
        if words[:3] == ["ip", "link", "add"]:
            args = words[4:] if words[3:4] == ["name"] else words[3:]
            if args[1:3] == ["type", "bridge"]:
                bridges.setdefault(args[0], set())
        elif words[:3] == ["ip", "link", "set"]:
            args = words[4:] if words[3:4] == ["dev"] else words[3:]
            if args[1:2] == ["master"] and args[2] in bridges:
                bridges[args[2]].add(args[0])
    return [ports for ports in bridges.values() if ports]


def _generate_layer1_topology(
    topology_file: Path, nodes: list[NodeInfo], snapshot_dir: Path
) -> None:
    """Generate batfish/layer1_topology.json from containerlab topology links.

    A link between two vendor nodes is an edge. A ``linux`` node that bridges
    its ports is not itself in the snapshot: every two vendor interfaces
    attached to one of its bridges get an edge.
    """
    topo = yaml.safe_load(topology_file.read_text()).get("topology", {})
    links = topo.get("links", [])
    if not links:
        return

    nodes_by_name = {n.name: n for n in nodes}
    default_kind = (topo.get("defaults") or {}).get("kind")
    linux_nodes = {
        name: node or {}
        for name, node in (topo.get("nodes") or {}).items()
        if (node or {}).get("kind", default_kind) == "linux"
    }

    def vendor_end(node_name: str, eth: str) -> dict[str, str]:
        node = nodes_by_name[node_name]
        iface = _batfish_interface_name(eth, node, snapshot_dir)
        return {"hostname": node_name, "interfaceName": iface}

    edges = []
    # For each linux node, its links to vendor nodes: (its port, the far end).
    attached: dict[str, list[tuple[str, str, str]]] = {}
    for link in links:
        endpoints = link.get("endpoints", [])
        if len(endpoints) != 2:
            continue
        parts = [ep.split(":", 1) for ep in endpoints]
        if any(len(p) != 2 for p in parts):
            continue
        node1_name, eth1 = parts[0]
        node2_name, eth2 = parts[1]
        if node1_name in nodes_by_name and node2_name in nodes_by_name:
            edges.append(
                {
                    "node1": vendor_end(node1_name, eth1),
                    "node2": vendor_end(node2_name, eth2),
                }
            )
            continue
        for (name, port), (peer, peer_eth) in (parts, parts[::-1]):
            if name in linux_nodes and peer in nodes_by_name:
                attached.setdefault(name, []).append((port, peer, peer_eth))

    for name, vendor_links in attached.items():
        bridges = _bridges(linux_nodes[name].get("exec") or [])
        if not bridges:
            peers = sorted({peer for _, peer, _ in vendor_links})
            if len(peers) > 1:
                print(
                    f"  No layer-1 edges written for {name}: a linux node linked "
                    f"to {', '.join(peers)} that is not read as a bridge"
                )
            continue
        for ports in bridges:
            ends = [
                vendor_end(peer, peer_eth)
                for port, peer, peer_eth in vendor_links
                if port in ports
            ]
            edges += [{"node1": a, "node2": b} for a, b in combinations(ends, 2)]

    if edges:
        batfish_dir = snapshot_dir / "batfish"
        batfish_dir.mkdir(parents=True, exist_ok=True)
        l1_file = batfish_dir / "layer1_topology.json"
        l1_file.write_text(json.dumps({"edges": edges}, indent=4) + "\n")
        print(f"  Generated layer1_topology.json with {len(edges)} edges")
