"""Convergence and health checking for containerlab nodes."""

from __future__ import annotations

import ipaddress
import json
import re
import time

from lab_builder.device import (
    ConsoleError,
    SshConfigError,
    SshPermanentError,
    check_ssh_reachable,
    console,
    quiet_paramiko,
    run_command,
    wait_for_ssh,
)
from lab_builder.models import HealthStatus, NodeInfo
from lab_validation.parsers.arista.commands.bgp_neighbors import (
    parse_show_ip_bgp_neighbors_vrf_all_json,
)
from lab_validation.parsers.ios.commands.bgp_neighbors import (
    parse_show_ip_bgp_all_neighbor,
)

# ---------------------------------------------------------------------------
# Junos health checks
# ---------------------------------------------------------------------------


def _junos_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP neighbors are Established. Returns None if no BGP configured."""
    try:
        output = run_command(node, "show bgp neighbor | display json", timeout=10)
        data = json.loads(output)
    except Exception:
        return False

    neighbors = data.get("bgp-information", [{}])
    if not neighbors:
        return None

    bgp_info = neighbors[0] if isinstance(neighbors, list) else neighbors
    peers = bgp_info.get("bgp-peer", [])
    if not peers:
        return None

    for peer in peers:
        state_entries = peer.get("peer-state", [])
        state = state_entries[0].get("data", "") if state_entries else ""
        if state != "Established":
            return False
    return True


def _junos_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are Full. Returns None if no OSPF configured."""
    try:
        output = run_command(node, "show ospf neighbor | display json", timeout=10)
        data = json.loads(output)
    except Exception:
        return False

    ospf_info = data.get("ospf-neighbor-information", [{}])
    if not ospf_info:
        return None

    info = ospf_info[0] if isinstance(ospf_info, list) else ospf_info
    neighbors = info.get("ospf-neighbor", [])
    if not neighbors:
        return None

    for nbr in neighbors:
        state_entries = nbr.get("ospf-neighbor-state", [])
        state = state_entries[0].get("data", "") if state_entries else ""
        if state != "Full":
            return False
    return True


def _junos_check_isis(node: NodeInfo) -> bool | None:
    """Check if all ISIS adjacencies are Up. Returns None if no ISIS configured."""
    try:
        output = run_command(node, "show isis adjacency | display json", timeout=10)
        data = json.loads(output)
    except Exception:
        return False

    isis_info = data.get("isis-adjacency-information", [{}])
    if not isis_info:
        return None

    info = isis_info[0] if isinstance(isis_info, list) else isis_info
    adjs = info.get("isis-adjacency", [])
    if not adjs:
        return None

    for adj in adjs:
        state_entries = adj.get("adjacency-state", [])
        state = state_entries[0].get("data", "") if state_entries else ""
        if state != "Up":
            return False
    return True


def _junos_check_platform_warnings(node: NodeInfo) -> list[str]:
    """Check for 'unsupported platform' warnings in the running config.

    Junos silently ignores config blocks that aren't supported on the
    platform (e.g., family ethernet-switching on VMX). These show up as
    '## Warning: configuration block ignored: unsupported platform'
    comments in 'show configuration'.
    """
    try:
        output = run_command(node, "show configuration", timeout=10)
    except Exception:
        return []
    warnings = []
    for line in output.splitlines():
        if "unsupported platform" in line.lower():
            warnings.append(line.strip())
    return warnings


# ---------------------------------------------------------------------------
# Arista EOS health checks
# ---------------------------------------------------------------------------


# Unlike "show ip bgp ...", lists the peers with IPv6 addresses too.
ARISTA_BGP_NEIGHBOR_COMMAND = "show bgp neighbors vrf all | json"


def arista_bgp_neighbor_states(output: str) -> dict[str, list[str]]:
    """Map each neighbor on EOS to its states, one per VRF that has it.

    Raises ValueError if EOS could not convert the output to JSON.
    """
    neighbors = parse_show_ip_bgp_neighbors_vrf_all_json(output)
    if neighbors is None:
        raise ValueError("EOS could not convert the BGP neighbors to JSON")
    states: dict[str, list[str]] = {}
    for n in neighbors:
        states.setdefault(n.peer_address, []).append(n.state)
    return states


def _arista_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP peers in all VRFs are Established."""
    try:
        output = run_command(node, ARISTA_BGP_NEIGHBOR_COMMAND, timeout=10)
        states = arista_bgp_neighbor_states(output)
    except Exception:
        return False

    if not states:
        return None
    return all(s == "Established" for ss in states.values() for s in ss)


def _arista_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are full via 'show ip ospf neighbor | json'."""
    try:
        output = run_command(node, "show ip ospf neighbor | json", timeout=10)
        data = json.loads(output)
    except Exception:
        return False

    vrfs = data.get("vrfs", {})
    if not vrfs:
        return None

    found_any = False
    for vrf_info in vrfs.values():
        for inst in vrf_info.get("instList", {}).values():
            neighbors = inst.get("ospfNeighborEntries", [])
            for nbr in neighbors:
                found_any = True
                state = nbr.get("adjacencyState", "")
                if state != "full":
                    return False

    return True if found_any else None


def _arista_check_isis(node: NodeInfo) -> bool | None:
    """Check if all ISIS adjacencies are up via 'show isis neighbors | json'."""
    try:
        output = run_command(node, "show isis neighbors | json", timeout=10)
        data = json.loads(output)
    except Exception:
        return False

    vrfs = data.get("vrfs", {})
    if not vrfs:
        return None

    found_any = False
    for vrf_info in vrfs.values():
        for inst in vrf_info.get("isisInstances", {}).values():
            neighbors = inst.get("neighbors", {})
            for nbr_list in neighbors.values():
                for adj in nbr_list.get("adjacencies", []):
                    found_any = True
                    state = adj.get("state", "")
                    if state != "up":
                        return False

    return True if found_any else None


# ---------------------------------------------------------------------------
# NX-OS health checks
# ---------------------------------------------------------------------------


def _nxos_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP neighbors are Established via 'show ip bgp summary'."""
    try:
        output = run_command(node, "show ip bgp summary", timeout=10)
    except Exception:
        return False

    # NX-OS text output: lines with neighbor IPs have state in last column.
    # If numeric, it's a prefix count (Established). Otherwise it's a state name.
    found_any = False
    for line in output.splitlines():
        parts = line.split()
        if not parts:
            continue
        # Neighbor lines start with an IP address
        first = parts[0]
        if not all(c.isdigit() or c == "." for c in first) or first.count(".") != 3:
            continue
        found_any = True
        state = parts[-1]
        # A numeric last field means prefix count -> Established
        if not state.isdigit():
            return False

    return True if found_any else None


def _nxos_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are FULL via 'show ip ospf neighbors'."""
    try:
        output = run_command(node, "show ip ospf neighbors", timeout=10)
    except Exception:
        return False

    found_any = False
    for line in output.splitlines():
        parts = line.split()
        if not parts:
            continue
        first = parts[0]
        if not all(c.isdigit() or c == "." for c in first) or first.count(".") != 3:
            continue
        found_any = True
        # State field is typically column index 2 (e.g., "FULL/  -" or "FULL/DR")
        state_col = parts[2] if len(parts) > 2 else ""
        if not state_col.upper().startswith("FULL"):
            return False

    return True if found_any else None


def _nxos_check_isis(node: NodeInfo) -> bool | None:
    """Check if all ISIS adjacencies are UP via 'show isis adjacency'.

    NX-OS prints one row per adjacency; the State column reads ``UP`` when the
    adjacency is established (other values: ``INIT``, ``DOWN``). Returns None
    when no IS-IS instance/adjacency is present.
    """
    try:
        output = run_command(node, "show isis adjacency", timeout=10)
    except Exception:
        return False

    if "ISIS process" not in output and "IS-IS process" not in output:
        return None

    found_any = False
    for line in output.splitlines():
        tokens = line.split()
        # Adjacency rows carry a State token; UP means established.
        if "UP" in (t.upper() for t in tokens):
            found_any = True
            continue
        if any(t.upper() in ("INIT", "DOWN") for t in tokens):
            return False
    return True if found_any else None


# ---------------------------------------------------------------------------
# Cisco IOS-XE health checks
# ---------------------------------------------------------------------------

IOSXE_BGP_NEIGHBOR_COMMAND = "show ip bgp all neighbor"


def iosxe_bgp_neighbor_states(output: str) -> dict[str, list[str]]:
    """Map each neighbor in IOS-XE 'show ip bgp all neighbor' to its states.

    A neighbor may have several states: one per address family, and one per
    VRF that has a neighbor of that address.
    """
    states: dict[str, list[str]] = {}
    for n in parse_show_ip_bgp_all_neighbor(output):
        states.setdefault(n.neighbor, []).append(n.state)
    return states


IOSXR_BGP_NEIGHBOR_COMMAND = "show bgp all all neighbors"
ASA_BGP_NEIGHBOR_COMMAND = "show bgp neighbors"


def _iosxe_check_bgp(
    node: NodeInfo, command: str = IOSXE_BGP_NEIGHBOR_COMMAND
) -> bool | None:
    """Check if all BGP neighbors are Established."""
    try:
        output = run_command(node, command, timeout=10)
    except Exception:
        return False

    states = iosxe_bgp_neighbor_states(output)
    if not states:
        return None
    return all(s == "Established" for ss in states.values() for s in ss)


def _iosxe_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are FULL via 'show ip ospf neighbor'.

    Neighbor rows start with the neighbor router ID; the State column is the
    third token (e.g. ``FULL/DR``). Output is empty without OSPF neighbors.
    """
    try:
        output = run_command(node, "show ip ospf neighbor", timeout=10)
    except Exception:
        return False

    found_any = False
    for line in output.splitlines():
        parts = line.split()
        if not parts or not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", parts[0]):
            continue
        found_any = True
        if not parts[2].upper().startswith("FULL"):
            return False
    return True if found_any else None


def _iosxe_check_isis(node: NodeInfo) -> bool | None:
    """Check if all IS-IS adjacencies are Up via 'show clns neighbors'.

    Rows follow a ``System Id  Interface  SNPA  State ...`` header; State is
    the fourth token. Returns None when CLNS is disabled or no rows exist.
    """
    try:
        output = run_command(node, "show clns neighbors", timeout=10)
    except Exception:
        return False

    found_any = False
    in_table = False
    for line in output.splitlines():
        if line.startswith("System Id"):
            in_table = True
            continue
        parts = line.split()
        if not in_table or len(parts) < 4:
            continue
        found_any = True
        if parts[3] != "Up":
            return False
    return True if found_any else None


# ---------------------------------------------------------------------------
# Nokia SR OS health checks
#
# SR OS "show" commands cannot pipe to json (JSON is an `info`-family feature:
# `info json /state ...`). These convergence checks just parse the text output
# of the standard show commands, which is sufficient for a yes/no "converged?"
# poll. The BGP summary format is verified against a running SR-SIM; OSPF/ISIS
# parsing follows the documented column formats and is refined when a lab
# exercises those protocols. On unexpected output the checks return False (not
# converged), keeping the poller waiting.
# ---------------------------------------------------------------------------

_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _sros_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP neighbors are Established via 'show router bgp summary'.

    SR OS prints each neighbor across two lines: the peer address alone, then a
    line ending in the ``State|Rcv/Act/Sent`` column. An established peer shows
    prefix counts like ``1/1/1`` (optionally followed by ``(IPv4)``); a
    non-established peer shows a state word (``Active``, ``Connect``, etc.).
    """
    try:
        output = run_command(node, "show router bgp summary", timeout=10)
    except Exception:
        return False

    if "BGP is not configured" in output:
        return None

    lines = output.splitlines()
    states: list[str] = []
    for i, line in enumerate(lines):
        if not _IPV4_RE.match(line.strip()):
            continue
        for follow in lines[i + 1 :]:
            tokens = follow.split()
            if not tokens:
                continue
            if tokens[-1].startswith("(") and len(tokens) > 1:
                tokens = tokens[:-1]
            states.append(tokens[-1])
            break

    if not states:
        return None
    for state in states:
        established = "/" in state and all(p.isdigit() for p in state.split("/"))
        if not established:
            return False
    return True


def _sros_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are Full via 'show router ospf neighbor'.

    SR OS prints each neighbor across two lines: ``Interface-Name Rtr-Id State
    Pri RetxQ TTL``, then the Area-Id alone. The State is ``Full`` when
    adjacent.
    """
    try:
        output = run_command(node, "show router ospf neighbor", timeout=10)
    except Exception:
        return False
    return _sros_ospf_neighbors_full(output)


def _sros_ospf_neighbors_full(output: str) -> bool | None:
    """Read `show router ospf neighbor`: whether every neighbor is Full.

    None when the output lists no neighbor.
    """
    found_any = False
    for line in output.splitlines():
        tokens = line.split()
        # A neighbor row has the neighbor's router ID second, then its state;
        # the Area-Id line under it has one token.
        if len(tokens) < 3 or not _IPV4_RE.match(tokens[1]):
            continue
        found_any = True
        if not tokens[2].lower().startswith("full"):
            return False
    return True if found_any else None


def _sros_check_isis(node: NodeInfo) -> bool | None:
    """Check if all ISIS adjacencies are Up via 'show router isis adjacency'.

    The adjacency table has a State column whose value is ``Up`` when adjacent.
    """
    try:
        output = run_command(node, "show router isis adjacency", timeout=10)
    except Exception:
        return False

    found_any = False
    for line in output.splitlines():
        tokens = line.split()
        if len(tokens) < 2:
            continue
        # Adjacency rows contain a State token of "Up"/"Down"; skip headers.
        lowered = [t.lower() for t in tokens]
        if "up" in lowered:
            found_any = True
            continue
        if "down" in lowered:
            return False
    return True if found_any else None


# ---------------------------------------------------------------------------
# FRR health checks via vtysh (SONiC's host wrapper, or FRR itself)
# ---------------------------------------------------------------------------

FRR_BGP_SUMMARY_COMMAND = "vtysh -c 'show bgp vrf all summary json'"
FRR_OSPF_NEIGHBOR_COMMAND = "vtysh -c 'show ip ospf neighbor json'"


def _frr_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP peers in all VRFs and address families are Established.

    Returns None when bgpd is not running (a containerlab FRR node whose
    daemons list omits it).
    """
    try:
        output = run_command(node, FRR_BGP_SUMMARY_COMMAND, timeout=10)
        if "bgpd is not running" in output:
            return None
        data = json.loads(output)
    except Exception:
        return False

    found_any = False
    for vrf_info in data.values():
        for af_info in vrf_info.values():
            for peer_info in af_info["peers"].values():
                found_any = True
                if peer_info["state"] != "Established":
                    return False

    return True if found_any else None


def _frr_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are Full.

    vtysh prints an empty object when there is no OSPF instance, and an empty
    "neighbors" object when the instance has no adjacency yet.
    """
    try:
        output = run_command(node, FRR_OSPF_NEIGHBOR_COMMAND, timeout=10)
        if "ospfd is not running" in output:
            return None
        data = json.loads(output)
    except Exception:
        return False

    if not data:
        return None
    neighbors = [n for entries in data["neighbors"].values() for n in entries]
    if not neighbors:
        return False
    return all(n["nbrState"].startswith("Full") for n in neighbors)


# ---------------------------------------------------------------------------
# Fortinet FortiOS health checks
# ---------------------------------------------------------------------------

FORTIOS_BGP_SUMMARY_COMMAND = "get router info bgp summary"


def _is_ip_address(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def fortios_bgp_neighbor_states(output: str) -> dict[str, str]:
    """Map each neighbor in FortiOS 'get router info bgp summary' to its state.

    In the neighbor table, the last column of an Established peer is its
    received prefix count; otherwise it is the session state.
    """
    states: dict[str, str] = {}
    for line in output.splitlines():
        parts = line.split()
        if not parts or not _is_ip_address(parts[0]):
            continue
        state = parts[-1]
        states[parts[0]] = "Established" if state.isdigit() else state
    return states


def _fortios_check_bgp(node: NodeInfo) -> bool | None:
    """Check if all BGP neighbors are Established."""
    try:
        output = run_command(node, FORTIOS_BGP_SUMMARY_COMMAND, timeout=10)
    except Exception:
        return False

    states = fortios_bgp_neighbor_states(output)
    if not states:
        return None
    return all(s == "Established" for s in states.values())


def _fortios_check_ospf(node: NodeInfo) -> bool | None:
    """Check if all OSPF neighbors are Full via 'get router info ospf neighbor'.

    Neighbor rows start with the neighbor router ID; the State column is the
    third token (e.g. ``Full/DR`` or ``Full/``). Output is empty without
    OSPF.
    """
    try:
        output = run_command(node, "get router info ospf neighbor", timeout=10)
    except Exception:
        return False

    found_any = False
    for line in output.splitlines():
        parts = line.split()
        if not parts or not _is_ip_address(parts[0]):
            continue
        found_any = True
        if not parts[2].startswith("Full"):
            return False
    return True if found_any else None


# ---------------------------------------------------------------------------
# Dispatch by vendor
# ---------------------------------------------------------------------------


_PROTOCOLS = ("BGP", "OSPF", "IS-IS")

# The protocols that are not polled, by vendor profile name.
_NOT_POLLED = {
    "aoscx": ("BGP", "OSPF", "IS-IS"),
    "asa": ("OSPF", "IS-IS"),
    "fortios": ("IS-IS",),
    "frr": ("IS-IS",),
    "iosxr": ("OSPF", "IS-IS"),
    "sonic": ("OSPF", "IS-IS"),
}


def polled_protocols(node: NodeInfo) -> list[str]:
    """The protocols whose sessions health-check looks for on a node."""
    skipped = _NOT_POLLED.get(node.profile.name, ())
    return [p for p in _PROTOCOLS if p not in skipped]


def check_bgp_established(node: NodeInfo) -> bool | None:
    if "BGP" not in polled_protocols(node):
        return None
    if node.profile.name == "iosxr":
        return _iosxe_check_bgp(node, IOSXR_BGP_NEIGHBOR_COMMAND)
    if node.profile.name == "asa":
        return _iosxe_check_bgp(node, ASA_BGP_NEIGHBOR_COMMAND)
    if node.profile.name in ("sonic", "frr"):
        return _frr_check_bgp(node)
    if node.profile.name == "arista":
        return _arista_check_bgp(node)
    if node.profile.name == "nx":
        return _nxos_check_bgp(node)
    if node.profile.name == "iosxe":
        return _iosxe_check_bgp(node)
    if node.profile.name == "sros":
        return _sros_check_bgp(node)
    if node.profile.name == "fortios":
        return _fortios_check_bgp(node)
    return _junos_check_bgp(node)


def check_ospf_full(node: NodeInfo) -> bool | None:
    if "OSPF" not in polled_protocols(node):
        return None
    if node.profile.name == "frr":
        return _frr_check_ospf(node)
    if node.profile.name == "arista":
        return _arista_check_ospf(node)
    if node.profile.name == "nx":
        return _nxos_check_ospf(node)
    if node.profile.name == "iosxe":
        return _iosxe_check_ospf(node)
    if node.profile.name == "sros":
        return _sros_check_ospf(node)
    if node.profile.name == "fortios":
        return _fortios_check_ospf(node)
    return _junos_check_ospf(node)


def check_isis_up(node: NodeInfo) -> bool | None:
    if "IS-IS" not in polled_protocols(node):
        return None
    if node.profile.name == "arista":
        return _arista_check_isis(node)
    if node.profile.name == "nx":
        return _nxos_check_isis(node)
    if node.profile.name == "iosxe":
        return _iosxe_check_isis(node)
    if node.profile.name == "sros":
        return _sros_check_isis(node)
    return _junos_check_isis(node)


def check_platform_warnings(node: NodeInfo) -> list[str]:
    if node.profile.name in (
        "arista",
        "nx",
        "iosxe",
        "iosxr",
        "asa",
        "sros",
        "aoscx",
        "sonic",
        "frr",
        "fortios",
    ):
        return []
    return _junos_check_platform_warnings(node)


# ---------------------------------------------------------------------------
# Orchestration (unchanged)
# ---------------------------------------------------------------------------


def check_node_health(node: NodeInfo) -> HealthStatus:
    """Run all health checks on a single node."""
    status = HealthStatus(node=node.name)

    try:
        status.ssh_reachable = wait_for_ssh(node, timeout=10, interval=5)
    except SshConfigError as e:
        status.ssh_reachable = False
        status.details = f"SSH configuration error: {e}"
        return status
    except SshPermanentError:
        status.ssh_reachable = False
        status.details = "SSH authentication failed"
        return status
    if not status.ssh_reachable:
        status.details = "SSH not reachable"
        return status

    status.bgp_established = check_bgp_established(node)
    status.ospf_full = check_ospf_full(node)
    status.isis_up = check_isis_up(node)

    parts = []
    if status.bgp_established is not None:
        parts.append(f"BGP={'up' if status.bgp_established else 'NOT established'}")
    if status.ospf_full is not None:
        parts.append(f"OSPF={'Full' if status.ospf_full else 'NOT Full'}")
    if status.isis_up is not None:
        parts.append(f"ISIS={'Up' if status.isis_up else 'NOT Up'}")
    if not parts:
        polled = polled_protocols(node)
        parts.append(
            f"no sessions found (looked for {', '.join(polled)})"
            if polled
            else f"no routing protocols polled on {node.profile.name}"
        )
    status.details = ", ".join(parts)

    return status


def wait_for_convergence(
    nodes: list[NodeInfo],
    timeout: int = 600,
    interval: int = 20,
) -> list[HealthStatus]:
    """Wait for all nodes to boot and routing protocols to converge.

    First waits for SSH on all nodes, then polls protocol status.
    """
    print("Waiting for SSH on all nodes...")
    boot_timeout = max(n.profile.boot_timeout_seconds for n in nodes)
    for node in nodes:
        try:
            if not wait_for_ssh(node, timeout=boot_timeout, interval=15):
                print(f"  {node.name}: TIMEOUT waiting for SSH")
                return [HealthStatus(node=n.name, details="SSH timeout") for n in nodes]
        except SshConfigError as e:
            print(f"  {node.name}: SSH configuration error: {e}")
            return [HealthStatus(node=n.name, details=str(e)) for n in nodes]
        except SshPermanentError:
            print(f"  {node.name}: SSH authentication failed persistently")
            return [HealthStatus(node=n.name, details="SSH auth failed") for n in nodes]

    print("All nodes reachable. Waiting for routing protocol convergence...")
    deadline = time.time() + timeout
    while time.time() < deadline:
        statuses = []
        for node in nodes:
            print(f"  Checking {node.name}...", end="", flush=True)
            s = check_node_health(node)
            print(f" {'OK' if s.healthy else 'WAITING'} - {s.details}")
            statuses.append(s)
        all_healthy = all(s.healthy for s in statuses)

        if all_healthy:
            print("All nodes converged. Checking for platform warnings...")
            for node, s in zip(nodes, statuses):
                s.platform_warnings = check_platform_warnings(node)
                for w in s.platform_warnings:
                    print(f"  WARNING {s.node}: {w}")
            return statuses

        remaining = int(deadline - time.time())
        print(f"  Retrying in {interval}s ({remaining}s remaining)...")
        time.sleep(interval)

    print("Convergence timeout reached.")
    return [check_node_health(node) for node in nodes]


# What is run on the console of a node that never answered SSH. None of it
# changes the config.
CONSOLE_DIAGNOSIS = ("show system core-dumps", "configure", "commit check")


def diagnose_over_console(nodes: list[NodeInfo]) -> None:
    """Print why SSH may not answer, as each node's serial console has it.

    *nodes* are those that something failed on after their containers were
    healthy. Each that has a console and does not answer SSH now is asked for
    its core dumps and what "commit check" says of its config.
    """
    # paramiko logs a failed attempt from its own thread, maybe after the
    # attempt is over, so it is kept quiet until the console has answered.
    with quiet_paramiko():
        for node in nodes:
            if node.profile.serial_console:
                _diagnose_node(node)


def _diagnose_node(node: NodeInfo) -> None:
    try:
        if check_ssh_reachable(node):
            return
    except SshPermanentError:
        return  # SSH answered, and refused the login.
    print(f"{node.name}: no SSH; asking its serial console why...", flush=True)
    try:
        with console(node) as run:
            for command in CONSOLE_DIAGNOSIS:
                print(f"{node.name}: {command}")
                print(run(command), flush=True)
    except ConsoleError as e:
        print(f"{node.name}: {e}")
