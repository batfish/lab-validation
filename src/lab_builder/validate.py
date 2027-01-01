"""Topology-level validation checks for containerlab labs.

Verifies that the lab is actually demonstrating the intended behavior before
collection. With a timeout, it also waits for the lab to get there.
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import yaml

from lab_builder.device import run_command
from lab_builder.health import (
    ARISTA_BGP_NEIGHBOR_COMMAND,
    ASA_BGP_NEIGHBOR_COMMAND,
    FORTIOS_BGP_SUMMARY_COMMAND,
    FRR_BGP_SUMMARY_COMMAND,
    IOSXE_BGP_NEIGHBOR_COMMAND,
    IOSXR_BGP_NEIGHBOR_COMMAND,
    arista_bgp_neighbor_states,
    fortios_bgp_neighbor_states,
    iosxe_bgp_neighbor_states,
)
from lab_builder.models import NodeInfo
from lab_validation.parsers.common.utils import convert_cisco_intf_name
from lab_validation.parsers.ios.commands.show_bgp_detail import parse_show_bgp_detail
from lab_validation.parsers.iosxr.commands.interfaces import (
    parse_show_interfaces as parse_iosxr_show_interfaces,
)
from lab_validation.parsers.nxos.commands.spanning_tree import (
    parse_show_spanning_tree_types,
)


@dataclass
class CheckResult:
    """Result of a single validation check."""

    check_type: str
    node: str
    passed: bool
    detail: str
    description: str = ""
    # Set by the route and BGP peer lookups when the device's answer is that
    # there is no route, or that the peer is configured and not Established.
    # A failed check without it may be a command that failed.
    negative: bool = False


def load_checks(checks_path: Path) -> list[dict[str, Any]]:
    """Load checks from a YAML file."""
    data = yaml.safe_load(checks_path.read_text())
    checks: list[dict[str, Any]] = data.get("checks", [])
    return checks


def _find_node(nodes: list[NodeInfo], name: str) -> NodeInfo | None:
    for n in nodes:
        if n.name == name:
            return n
    return None


# ---------------------------------------------------------------------------
# Junos checks
# ---------------------------------------------------------------------------


def _junos_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an interface is operationally up with no hardware-down flag.

    For logical interfaces (e.g., irb.100), checks the parent physical
    interface for oper-status and the logical unit for iff-hardware-down.
    """
    parts = interface.split(".")
    phys_name = parts[0]
    unit = parts[1] if len(parts) > 1 else None

    try:
        output = run_command(node, f"show interfaces {phys_name} | display json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    phys_list = data.get("interface-information", [{}])[0].get("physical-interface", [])
    if not phys_list:
        return CheckResult(
            "interface_up", node.name, False, f"{phys_name}: not found in output"
        )

    phys = phys_list[0]
    oper = phys.get("oper-status", [{}])[0].get("data", "")
    if oper != "up":
        return CheckResult(
            "interface_up", node.name, False, f"{phys_name}: oper-status={oper}"
        )

    if unit is None:
        return CheckResult(
            "interface_up", node.name, True, f"{phys_name}: oper-status=up"
        )

    for li in phys.get("logical-interface", []):
        li_name = li.get("name", [{}])[0].get("data", "")
        if li_name == interface:
            flags = li.get("if-config-flags", [{}])
            if isinstance(flags, list):
                flags = flags[0] if flags else {}
            if "iff-hardware-down" in flags:
                return CheckResult(
                    "interface_up",
                    node.name,
                    False,
                    f"{interface}: iff-hardware-down",
                )
            return CheckResult(
                "interface_up", node.name, True, f"{interface}: up, no hardware-down"
            )

    return CheckResult(
        "interface_up", node.name, False, f"{interface}: logical unit not found"
    )


def _junos_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route exists in a specific routing table."""
    try:
        output = run_command(
            node, f"show route table {table} {prefix} exact | display json"
        )
        data = json.loads(output)
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    tables = data.get("route-information", [{}])[0].get("route-table", [])
    for t in tables:
        tname = t.get("table-name", [{}])[0].get("data", "")
        if tname == table:
            routes = t.get("rt", [])
            if routes:
                return CheckResult(
                    "route_exists",
                    node.name,
                    True,
                    f"{prefix} in {table}: found ({len(routes)} entries)",
                )

    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative="route-information" in data,
    )


def _junos_check_bgp_peer(node: NodeInfo, neighbor: str) -> CheckResult:
    """Check that a specific BGP peer is in Established state."""
    try:
        output = run_command(node, "show bgp neighbor | display json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult(
            "bgp_peer_established", node.name, False, f"command failed: {e}"
        )

    for peer in data.get("bgp-information", [{}])[0].get("bgp-peer", []):
        addr = peer.get("peer-address", [{}])[0].get("data", "")
        addr_clean = addr.split("+")[0]
        if addr_clean == neighbor:
            state = peer.get("peer-state", [{}])[0].get("data", "")
            if state == "Established":
                return CheckResult(
                    "bgp_peer_established",
                    node.name,
                    True,
                    f"{neighbor}: Established",
                )
            return CheckResult(
                "bgp_peer_established",
                node.name,
                False,
                f"{neighbor}: {state}",
                negative=bool(state),
            )

    return CheckResult(
        "bgp_peer_established", node.name, False, f"{neighbor}: peer not found"
    )


def _junos_check_bgp_peer_bufsize(
    node: NodeInfo,
    neighbor: str,
    receive_buffer: int | None,
    send_buffer: int | None,
) -> CheckResult:
    """Check the socket buffer sizes Junos reports for a BGP peer.

    Reads `receive-buffer-size` and `send-buffer-size` from the peer's
    `bgp-option-information` in `show bgp neighbor <n> | display json`.
    Junos omits a field when the buffer is unset or 0; None expects it
    to be absent.
    """
    check = "bgp_peer_bufsize"
    try:
        output = run_command(node, f"show bgp neighbor {neighbor} | display json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    for peer in data["bgp-information"][0]["bgp-peer"]:
        if peer["peer-address"][0]["data"].split("+")[0] != neighbor:
            continue
        options = peer["bgp-option-information"][0]
        actual = {
            field: int(options[field][0]["data"]) if field in options else None
            for field in ("receive-buffer-size", "send-buffer-size")
        }
        expected = {
            "receive-buffer-size": receive_buffer,
            "send-buffer-size": send_buffer,
        }
        return CheckResult(
            check, node.name, actual == expected, f"{neighbor}: {actual}"
        )

    return CheckResult(check, node.name, False, f"{neighbor}: peer not found")


_TRACE_UPDATE_HEADER = re.compile(r"BGP RECV (\S+)\+\d+ -> ")
_TRACE_NHOP = re.compile(r"BGP RECV\s+nhop (\S+) len \d+")
_TRACE_PREFIX = re.compile(r"BGP RECV\s+(\S+/\d+)\s*$")


def parse_junos_trace_update_next_hops(
    trace: str, neighbor: str, prefix: str
) -> list[str] | None:
    """Return the next hops of the last traced UPDATE from neighbor for prefix.

    Parses a BGP traceoptions file written with `flag update detail`. Each
    received message starts with a `BGP RECV <peer>+<port> -> ...` line;
    MP_REACH next hops follow as `nhop <addr> len <n>` lines, in the order
    they appear in the attribute. Returns None if no such UPDATE is traced.
    """
    found: list[str] | None = None
    peer: str | None = None
    nhops: list[str] = []
    for line in trace.splitlines():
        header = _TRACE_UPDATE_HEADER.search(line)
        if header:
            peer = header.group(1)
            nhops = []
            continue
        nhop = _TRACE_NHOP.search(line)
        if nhop:
            nhops.append(nhop.group(1))
            continue
        pfx = _TRACE_PREFIX.search(line)
        if pfx and peer == neighbor and pfx.group(1) == prefix:
            found = list(nhops)
    return found


def _junos_check_bgp_update_next_hops(
    node: NodeInfo,
    neighbor: str,
    prefix: str,
    trace_file: str,
    expected: list[str],
    link_local: bool,
    timeout: int = 15,
) -> CheckResult:
    """Check the MP_REACH next hops a Junos node receives for a prefix.

    Requires BGP traceoptions `file <trace_file>` with `flag update detail`.
    Clears the trace file, requests a route refresh from the neighbor, and
    parses the resulting UPDATE. `expected` lists the non-link-local next
    hops; `link_local` says whether one fe80:: next hop must also be
    present. Link-local addresses are derived from containerlab MACs, so
    only their presence is checked.
    """
    check = "bgp_update_next_hops"
    try:
        run_command(node, f"clear log {trace_file}")
        run_command(node, f"clear bgp neighbor {neighbor} soft-inbound")
        nhops = None
        deadline = time.monotonic() + timeout
        while nhops is None and time.monotonic() < deadline:
            time.sleep(1)
            trace = run_command(node, f'show log {trace_file} | match "BGP RECV"')
            nhops = parse_junos_trace_update_next_hops(trace, neighbor, prefix)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    if nhops is None:
        return CheckResult(
            check,
            node.name,
            False,
            f"{prefix} from {neighbor}: no UPDATE traced in {timeout}s",
        )
    globals_ = [n for n in nhops if not n.lower().startswith("fe80:")]
    link_locals = [n for n in nhops if n.lower().startswith("fe80:")]
    ok = globals_ == expected and len(link_locals) == (1 if link_local else 0)
    return CheckResult(
        check, node.name, ok, f"{prefix} from {neighbor}: next hops {nhops}"
    )


@dataclass
class JunosBgpPath:
    """One BGP path from `show route ... detail | display json`."""

    active: bool
    originator_id: str | None
    cluster_list: list[str]
    inactive_reason: str | None


def parse_junos_bgp_paths(data: dict[str, Any], table: str) -> list[JunosBgpPath]:
    """Return the BGP paths in table from `show route <prefix> detail` JSON.

    The output must be for a single prefix. The active path has
    `active-tag` `*`; the others carry `inactive-reason`.
    """
    paths: list[JunosBgpPath] = []
    for t in data["route-information"][0].get("route-table", []):
        if t["table-name"][0]["data"] != table:
            continue
        for rt in t["rt"]:
            for entry in rt["rt-entry"]:
                if entry["protocol-name"][0]["data"] != "BGP":
                    continue
                attrs = entry["bgp-path-attributes"][0]
                originator = attrs.get("attr-originator-id")
                clusters = attrs.get("attr-cluster-list")
                reason = entry.get("inactive-reason")
                paths.append(
                    JunosBgpPath(
                        active=entry["active-tag"][0].get("data") == "*",
                        originator_id=(
                            originator[0]["attr-value"][0]["data"]
                            if originator
                            else None
                        ),
                        cluster_list=(
                            clusters[0]["attr-value"][0]["data"].split()
                            if clusters
                            else []
                        ),
                        inactive_reason=reason[0]["data"] if reason else None,
                    )
                )
    return paths


def _junos_check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    """Check the next-hop IPs (and optionally metric) of a prefix's active route on Junos.

    'table' is a Junos routing table name, e.g. 'inet.0'. Every next hop with
    an address counts, including those of an ECMP route that Junos does not
    mark as selected. The metric is the route's MED if it has one, and
    otherwise its metric (OSPF, IS-IS, and static routes).
    """
    check = "route_next_hops"
    try:
        output = run_command(
            node, f"show route table {table} {prefix} exact | display json"
        )
        data = json.loads(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    # For a table it does not have, Junos answers with this and no
    # route-information.
    if "route-table-error" in data:
        error = data["route-table-error"][0]["route-table-error-str"][0]["data"]
        return CheckResult(check, node.name, False, f"table {table}: {error}")

    active = [
        entry
        for t in data["route-information"][0].get("route-table", [])
        if t["table-name"][0]["data"] == table
        for rt in t["rt"]
        if rt["rt-destination"][0]["data"] == prefix
        for entry in rt["rt-entry"]
        if entry["active-tag"][0].get("data") == "*"
    ]
    if not active:
        return CheckResult(check, node.name, False, f"{prefix}: no active route")
    entry = active[0]
    actual = sorted(nh["to"][0]["data"] for nh in entry["nh"] if "to" in nh)
    metric_field = entry.get("med") or entry.get("metric")
    actual_metric = int(metric_field[0]["data"]) if metric_field else None
    detail = f"{prefix}: via {actual}, metric {actual_metric}"
    passed = actual == sorted(next_hops) and (metric is None or actual_metric == metric)
    return CheckResult(check, node.name, passed, detail)


def _junos_check_bgp_active_path(
    node: NodeInfo,
    table: str,
    prefix: str,
    originator_id: str,
    inactive_reason: str | None,
) -> CheckResult:
    """Check which BGP path Junos selects for a prefix.

    The active path must have ORIGINATOR_ID originator_id. If
    inactive_reason is given, every other BGP path must report it.
    """
    check = "bgp_active_path"
    try:
        output = run_command(
            node, f"show route table {table} {prefix} exact detail | display json"
        )
        paths = parse_junos_bgp_paths(json.loads(output), table)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    active = [p for p in paths if p.active]
    inactive = [p for p in paths if not p.active]
    ok = (
        len(active) == 1
        and active[0].originator_id == originator_id
        and bool(inactive)
        and (
            inactive_reason is None
            or all(p.inactive_reason == inactive_reason for p in inactive)
        )
    )
    summary = "; ".join(
        f"{'*' if p.active else ' '}originator {p.originator_id} "
        f"cluster list {p.cluster_list}"
        + ("" if p.active else f" inactive: {p.inactive_reason}")
        for p in paths
    )
    return CheckResult(check, node.name, ok, f"{prefix} in {table}: {summary}")


# ---------------------------------------------------------------------------
# Arista EOS checks
# ---------------------------------------------------------------------------


def _arista_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an interface is operationally up on Arista EOS."""
    try:
        output = run_command(node, f"show interfaces {interface} | json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    interfaces = data.get("interfaces", {})
    if interface not in interfaces:
        return CheckResult(
            "interface_up", node.name, False, f"{interface}: not found in output"
        )

    intf = interfaces[interface]
    line_status = intf.get("lineProtocolStatus", "")
    intf_status = intf.get("interfaceStatus", "")
    if line_status == "up" and intf_status == "connected":
        return CheckResult(
            "interface_up", node.name, True, f"{interface}: connected/up"
        )
    return CheckResult(
        "interface_up",
        node.name,
        False,
        f"{interface}: interfaceStatus={intf_status}, lineProtocol={line_status}",
    )


def _arista_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route exists in a VRF routing table on Arista EOS.

    The 'table' parameter uses Junos-style names (e.g., 'Tenant_A.inet.0').
    For Arista, we extract the VRF name (part before '.inet.0') and query
    'show ip route vrf <vrf> <prefix> | json'.
    """
    vrf = table.split(".")[0] if "." in table else table
    try:
        output = run_command(node, f"show ip route vrf {vrf} {prefix} | json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    vrfs = data.get("vrfs", {})
    vrf_info = vrfs.get(vrf, {})
    routes = vrf_info.get("routes", {})
    if prefix in routes:
        return CheckResult("route_exists", node.name, True, f"{prefix} in {vrf}: found")

    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {vrf}: not found",
        negative=vrf in vrfs,
    )


def _arista_check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    """Check the next-hop IPs (and optionally metric) of a prefix's route on Arista EOS.

    'table' is the VRF name.
    """
    check = "route_next_hops"
    try:
        output = run_command(node, f"show ip route vrf {table} {prefix} | json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    route = data["vrfs"][table]["routes"].get(prefix)
    if route is None:
        return CheckResult(check, node.name, False, f"{prefix}: no route")
    actual = sorted(via["nexthopAddr"] for via in route["vias"])
    detail = f"{prefix}: via {actual}, metric {route['metric']}"
    passed = actual == sorted(next_hops) and (
        metric is None or route["metric"] == metric
    )
    return CheckResult(check, node.name, passed, detail)


def _arista_check_bgp_peer(node: NodeInfo, neighbor: str) -> CheckResult:
    """Check that a BGP peer is Established in every VRF that has it on EOS."""
    check = "bgp_peer_established"
    try:
        output = run_command(node, ARISTA_BGP_NEIGHBOR_COMMAND)
        states = arista_bgp_neighbor_states(output).get(neighbor)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    if not states:
        return CheckResult(check, node.name, False, f"{neighbor}: peer not found")
    passed = all(s == "Established" for s in states)
    return CheckResult(
        check,
        node.name,
        passed,
        f"{neighbor}: {', '.join(states)}",
        negative="Established" not in states,
    )


# ---------------------------------------------------------------------------
# SONiC checks
# ---------------------------------------------------------------------------


def _sonic_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check a front-panel port's Oper and Admin columns in 'show interfaces status'."""
    try:
        output = run_command(node, f"show interfaces status {interface}")
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    lines = output.splitlines()
    header = lines[0].split()
    oper_col = header.index("Oper")
    admin_col = header.index("Admin")
    for line in lines[2:]:
        fields = line.split()
        if fields and fields[0] == interface:
            oper, admin = fields[oper_col], fields[admin_col]
            if oper == "up" and admin == "up":
                return CheckResult("interface_up", node.name, True, f"{interface}: up")
            return CheckResult(
                "interface_up",
                node.name,
                False,
                f"{interface}: oper {oper}, admin {admin}",
            )
    return CheckResult("interface_up", node.name, False, f"{interface}: not found")


def _frr_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a prefix is in a VRF's FRR RIB. 'table' is the VRF name."""
    family = "ipv6" if ":" in prefix else "ip"
    try:
        output = run_command(
            node, f"vtysh -c 'show {family} route vrf {table} {prefix} json'"
        )
        data = json.loads(output)
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    if prefix in data:
        return CheckResult(
            "route_exists", node.name, True, f"{prefix} in {table}: found"
        )
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=data == {},
    )


def _frr_check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    """Check the next-hop IPs (and optionally metric) of a prefix's selected route."""
    family = "ipv6" if ":" in prefix else "ip"
    try:
        output = run_command(
            node, f"vtysh -c 'show {family} route vrf {table} {prefix} json'"
        )
        data = json.loads(output)
    except Exception as e:
        return CheckResult("route_next_hops", node.name, False, f"command failed: {e}")

    selected = [r for r in data.get(prefix, []) if r.get("selected")]
    if not selected:
        return CheckResult(
            "route_next_hops", node.name, False, f"{prefix}: no selected route"
        )
    route = selected[0]
    actual = sorted(nh["ip"] for nh in route["nexthops"] if nh.get("active"))
    detail = f"{prefix}: via {actual}, metric {route.get('metric')}"
    passed = actual == sorted(next_hops) and (
        metric is None or route.get("metric") == metric
    )
    return CheckResult("route_next_hops", node.name, passed, detail)


def _frr_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check an interface's admin and oper status in vtysh 'show interface'."""
    try:
        output = run_command(node, f"vtysh -c 'show interface {interface} json'")
        data = json.loads(output)
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    info = data.get(interface)
    if info is None:
        return CheckResult("interface_up", node.name, False, f"{interface}: not found")
    admin = info.get("administrativeStatus")
    oper = info.get("operationalStatus")
    if admin == "up" and oper == "up":
        return CheckResult("interface_up", node.name, True, f"{interface}: up")
    return CheckResult(
        "interface_up", node.name, False, f"{interface}: oper {oper}, admin {admin}"
    )


def _frr_check_bgp_peer(node: NodeInfo, neighbor: str) -> CheckResult:
    """Check that a specific BGP peer is Established in any VRF/address family."""
    try:
        output = run_command(node, FRR_BGP_SUMMARY_COMMAND)
        data = json.loads(output)
    except Exception as e:
        return CheckResult(
            "bgp_peer_established", node.name, False, f"command failed: {e}"
        )

    for vrf_info in data.values():
        for af_info in vrf_info.values():
            peer = af_info["peers"].get(neighbor)
            if peer is None:
                continue
            state = peer["state"]
            return CheckResult(
                "bgp_peer_established",
                node.name,
                state == "Established",
                f"{neighbor}: {state}",
                negative=state != "Established",
            )
    return CheckResult(
        "bgp_peer_established", node.name, False, f"{neighbor}: peer not found"
    )


# ---------------------------------------------------------------------------
# Junos commit check validation
# ---------------------------------------------------------------------------


_JUNOS_ERROR_MARKER = re.compile(r"^\s*\^\s*$", re.MULTILINE)


def _junos_commit_check(
    node: NodeInfo, config_lines: list[str]
) -> tuple[bool | None, str]:
    """Load config lines on a Junos device and run 'commit check'.

    Returns (result, output) where result is:
      True  - commit check succeeded
      False - commit check was rejected (definitive failure output)
      None  - indeterminate (exception, timeout, or empty output)
    Always rolls back after the check so the device stays clean.
    """
    from lab_builder.device import connect

    conn = connect(node)
    try:
        conn.config_mode()
        for line in config_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            set_output: str = conn.send_command_timing(stripped)
            # A CLI syntax error rejects the line before it is loaded, so
            # the subsequent commit check would pass on an unchanged config.
            # Junos reports it as "error: syntax error, ..." or, for an
            # unknown keyword, a bare "syntax error." line. An invalid
            # numeric value ("Value ... is not within range", "Invalid
            # trailing data ...") has neither, only the "^" marker line.
            lowered = set_output.lower()
            if (
                "error:" in lowered
                or "syntax error" in lowered
                or _JUNOS_ERROR_MARKER.search(set_output)
            ):
                conn.send_command_timing("rollback 0")
                conn.exit_config_mode()
                return False, f"{stripped}: {set_output.strip()}"
        output: str = conn.send_command(
            "commit check", expect_string=r"#", read_timeout=30
        )
        conn.send_command_timing("rollback 0")
        conn.exit_config_mode()

        stripped_output = output.strip()
        if "configuration check succeeds" in output.lower():
            return True, stripped_output
        elif "error" in output.lower() or "failed" in output.lower():
            return False, stripped_output
        elif not stripped_output:
            return None, "empty output from commit check"
        else:
            return None, f"indeterminate output: {stripped_output}"
    except Exception as e:
        try:
            conn.send_command_timing("rollback 0")
            conn.exit_config_mode()
        except Exception:
            pass
        return None, f"exception: {e}"
    finally:
        conn.disconnect()


def _check_commit_rejects(
    node: NodeInfo, config_lines: list[str], expected_error: str | None
) -> CheckResult:
    """Verify that Junos rejects the given config lines at commit check."""
    result, output = _junos_commit_check(node, config_lines)
    if result is None:
        return CheckResult(
            "commit_check_rejects",
            node.name,
            False,
            f"indeterminate result: {output}",
        )
    if result:
        return CheckResult(
            "commit_check_rejects",
            node.name,
            False,
            f"expected rejection but commit check succeeded: {output}",
        )
    if expected_error and expected_error.lower() not in output.lower():
        return CheckResult(
            "commit_check_rejects",
            node.name,
            False,
            f"rejected but error text '{expected_error}' not found in: {output}",
        )
    return CheckResult(
        "commit_check_rejects",
        node.name,
        True,
        f"correctly rejected: {output[:120]}",
    )


def _check_commit_accepts(node: NodeInfo, config_lines: list[str]) -> CheckResult:
    """Verify that Junos accepts the given config lines at commit check."""
    result, output = _junos_commit_check(node, config_lines)
    if result is None:
        return CheckResult(
            "commit_check_accepts",
            node.name,
            False,
            f"indeterminate result: {output}",
        )
    if result:
        return CheckResult(
            "commit_check_accepts",
            node.name,
            True,
            "commit check succeeded",
        )
    return CheckResult(
        "commit_check_accepts",
        node.name,
        False,
        f"expected acceptance but commit check failed: {output}",
    )


# ---------------------------------------------------------------------------
# Nokia SR OS checks
#
# Text-based parsing of standard SR OS show commands. Conservative and
# verified against a running SR-SIM at lab build time; command syntax/output
# may need adjustment on the real device.
# ---------------------------------------------------------------------------


def _sros_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an SR OS router interface is up for IPv4 or IPv6.

    ``show router interface`` lists each interface's name, Adm, and Opr(v4/v6),
    so an interface that is up with IPv4 only reads ``Up/Down``.
    """
    check = "interface_up"
    try:
        output = run_command(node, f'show router interface "{interface}"')
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    # \s+ also spans the line break after a name on a line of its own.
    row = re.search(
        rf"^{re.escape(interface)}\s+(?P<admin>Up|Down)\s+"
        r"(?P<oper>(?:Up|Down)(?:/(?:Up|Down))?)\s",
        output,
        re.MULTILINE,
    )
    if row is None:
        return CheckResult(check, node.name, False, f"{interface}: not found")
    if row["admin"] == "Up" and "Up" in row["oper"].split("/"):
        return CheckResult(check, node.name, True, f"{interface}: up")
    return CheckResult(
        check,
        node.name,
        False,
        f"{interface}: admin {row['admin']}, oper {row['oper']}",
    )


def _sros_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route to a prefix exists in the SR OS route table.

    The *table* argument is accepted for signature parity; SR OS selects the
    routing instance via the command (base router here).
    """
    try:
        output = run_command(node, f"show router route-table {prefix}")
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    network = prefix.split("/")[0]
    if network in output:
        return CheckResult(
            "route_exists", node.name, True, f"{prefix} in {table}: found"
        )
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=re.search(r"No\. of Routes: 0\b", output) is not None,
    )


def _nxos_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route to a prefix exists in an NX-OS routing table.

    The *table* argument is the VRF name (``default`` for the global table).
    NX-OS ``show ip route <prefix> vrf <vrf>`` prints the matching prefix line
    when a route is installed and ``Route not found`` otherwise.
    """
    try:
        output = run_command(node, f"show ip route {prefix} vrf {table}")
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    network = prefix.split("/")[0]
    # An installed route echoes the prefix; "Route not found" (or an empty
    # table body) means it is absent.
    if "Route not found" not in output and network in output:
        return CheckResult(
            "route_exists", node.name, True, f"{prefix} in {table}: found"
        )
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative="Route not found" in output,
    )


def _nxos_rows(table: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """Rows of an NX-OS JSON ``TABLE_<name>``: one row is an object, several a list."""
    rows = table[f"TABLE_{name}"][f"ROW_{name}"]
    return rows if isinstance(rows, list) else [rows]


def _nxos_check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    """Check the best unicast next-hop IPs (and optionally metric) of a prefix on NX-OS.

    'table' is the VRF name.
    """
    check = "route_next_hops"
    try:
        output = run_command(node, f"show ip route {prefix} vrf {table} | json")
        data = json.loads(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    best = [
        path
        for vrf in _nxos_rows(data, "vrf")
        for addrf in _nxos_rows(vrf, "addrf")
        # No TABLE_prefix means the prefix has no route.
        if "TABLE_prefix" in addrf
        for row in _nxos_rows(addrf, "prefix")
        if row["ipprefix"] == prefix
        for path in _nxos_rows(row, "path")
        if path["ubest"] == "true"
    ]
    if not best:
        return CheckResult(check, node.name, False, f"{prefix}: no route")
    actual = sorted(path["ipnexthop"] for path in best)
    actual_metric = int(best[0]["metric"])
    detail = f"{prefix}: via {actual}, metric {actual_metric}"
    passed = actual == sorted(next_hops) and (metric is None or actual_metric == metric)
    return CheckResult(check, node.name, passed, detail)


def _nxos_check_bgp_peer(node: NodeInfo, neighbor: str) -> CheckResult:
    """Check that a BGP peer is Established on NX-OS.

    ``show ip bgp summary`` has no JSON output. In its neighbor table, the
    last column of an Established peer is its received prefix count;
    otherwise it is the session state.
    """
    check = "bgp_peer_established"
    try:
        output = run_command(node, "show ip bgp summary vrf all")
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    for line in output.splitlines():
        parts = line.split()
        if parts and parts[0] == neighbor:
            state = parts[-1]
            if state.isdigit():
                return CheckResult(check, node.name, True, f"{neighbor}: Established")
            return CheckResult(
                check, node.name, False, f"{neighbor}: {state}", negative=True
            )
    return CheckResult(check, node.name, False, f"{neighbor}: peer not found")


def _nxos_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an NX-OS interface is up.

    ``show interface <name> | json`` gives its operational state in
    ``state``: ``up``, or ``down`` with the reason in ``state_rsn_desc``.
    An SVI (``VlanN``) has no ``state``; its line protocol is in
    ``svi_line_proto``. NX-OS answers a name it does not have with an error,
    not JSON.
    """
    check = "interface_up"
    try:
        output = run_command(node, f"show interface {interface} | json")
        rows = _nxos_rows(json.loads(output), "interface")
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    for row in rows:
        if row["interface"].lower() == interface.lower():
            state = row["state"] if "state" in row else row["svi_line_proto"]
            if state == "up":
                return CheckResult(check, node.name, True, f"{interface}: up")
            detail = state
            if "state_rsn_desc" in row:
                detail += f" ({row['state_rsn_desc']})"
            return CheckResult(check, node.name, False, f"{interface}: {detail}")
    return CheckResult(check, node.name, False, f"{interface}: not found")


def _nxos_check_stp_port_type(
    node: NodeInfo, interface: str, port_type: str
) -> CheckResult:
    """Check the Type that NX-OS ``show spanning-tree`` gives a port, e.g.
    ``Edge P2p`` for an edge port, in every VLAN the port is in."""
    check = "stp_port_type"
    if node.profile.name != "nx":
        return CheckResult(
            check,
            node.name,
            False,
            f"{check} is not implemented for {node.profile.name}",
        )
    try:
        output = run_command(node, "show spanning-tree")
        types = parse_show_spanning_tree_types(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    actual = next(
        (t for name, t in types.items() if name.lower() == interface.lower()), None
    )
    if not actual:
        return CheckResult(
            check, node.name, False, f"{interface}: not in spanning tree"
        )
    passed = all(t == port_type for t in actual)
    return CheckResult(check, node.name, passed, f"{interface}: {', '.join(actual)}")


def _iosxe_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an IOS-XE interface and its line protocol are up."""
    try:
        output = run_command(node, f"show interfaces {interface}")
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    # IOS-XE 17.3 ends the first line with a space.
    first = output.strip().splitlines()[0].rstrip() if output.strip() else ""
    if first == f"{interface} is up, line protocol is up":
        return CheckResult("interface_up", node.name, True, f"{interface}: up")
    return CheckResult("interface_up", node.name, False, f"{interface}: {first}")


def _iosxe_show_route_command(table: str, prefix: str) -> str:
    network = ipaddress.ip_network(prefix)
    vrf = "" if table == "default" else f"vrf {table} "
    return f"show ip route {vrf}{network.network_address} {network.netmask}"


def _iosxe_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route to a prefix exists in an IOS-XE routing table.

    *table* is the VRF name, ``default`` for the global table. IOS prints
    ``Routing entry for <prefix>`` for an installed route and ``% Network not
    in table`` or ``% Subnet not in table`` otherwise.
    """
    try:
        output = run_command(node, _iosxe_show_route_command(table, prefix))
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    if f"Routing entry for {prefix}" in output:
        return CheckResult(
            "route_exists", node.name, True, f"{prefix} in {table}: found"
        )
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=re.search(r"% (Network|Subnet) not in table", output) is not None,
    )


def _iosxe_check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    """Check the next-hop IPs (and optionally metric) of a prefix's route on IOS-XE.

    *table* is the VRF name, ``default`` for the global table. A directly
    connected path has no next-hop IP.
    """
    check = "route_next_hops"
    try:
        output = run_command(node, _iosxe_show_route_command(table, prefix))
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    if f"Routing entry for {prefix}" not in output:
        return CheckResult(check, node.name, False, f"{prefix}: no route")
    entry, blocks = output.split("Routing Descriptor Blocks:")
    known_via = re.search(r'Known via "[^"]*", distance \d+, metric (\d+)', entry)
    assert known_via, output
    actual_metric = int(known_via.group(1))
    # A path starts "[*] <ip>[ (<vrf>)][, from ...]".
    actual = sorted(
        re.findall(
            r"^ *(?:\* )?(\d+\.\d+\.\d+\.\d+)(?= \(|,|\s*$)", blocks, re.MULTILINE
        )
    )
    detail = f"{prefix}: via {actual}, metric {actual_metric}"
    passed = actual == sorted(next_hops) and (metric is None or actual_metric == metric)
    return CheckResult(check, node.name, passed, detail)


def _cisco_check_bgp_peer(
    node: NodeInfo, neighbor: str, commands: tuple[str, ...]
) -> CheckResult:
    """Check that a BGP peer is Established wherever the commands list it.

    A peer is listed once per address family, and once per VRF that has a
    neighbor of that address.
    """
    check = "bgp_peer_established"
    states: list[str] = []
    for command in commands:
        try:
            output = run_command(node, command)
        except Exception as e:
            return CheckResult(check, node.name, False, f"command failed: {e}")
        states += iosxe_bgp_neighbor_states(output).get(neighbor, [])

    if not states:
        return CheckResult(check, node.name, False, f"{neighbor}: peer not found")
    passed = all(s == "Established" for s in states)
    return CheckResult(
        check,
        node.name,
        passed,
        f"{neighbor}: {', '.join(states)}",
        negative="Established" not in states,
    )


# ---------------------------------------------------------------------------
# Cisco IOS XR checks
# ---------------------------------------------------------------------------


# "show bgp all all neighbors" leaves out the neighbors in VRFs.
_IOSXR_BGP_NEIGHBOR_COMMANDS = (
    IOSXR_BGP_NEIGHBOR_COMMAND,
    "show bgp vrf all neighbors",
)


def _iosxr_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an IOS XR interface and its line protocol are up."""
    check = "interface_up"
    try:
        output = run_command(node, f"show interfaces {interface}")
        interfaces = parse_iosxr_show_interfaces(output)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    name = convert_cisco_intf_name(interface)
    for i in interfaces:
        if i.name != name:
            continue
        if i.admin_state == "up" and i.line_protocol == "up":
            return CheckResult(check, node.name, True, f"{interface}: up")
        return CheckResult(
            check,
            node.name,
            False,
            f"{interface}: admin {i.admin_state}, line protocol {i.line_protocol}",
        )
    return CheckResult(check, node.name, False, f"{interface}: not found")


def _iosxr_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route to an IPv4 prefix is in an IOS XR routing table.

    *table* is the VRF name, ``default`` for the global table. ``show route
    vrf all`` starts each VRF's table with ``VRF: <name>``. A route's line
    has its codes, then its prefix. The lines are matched here because the
    route parser does not read every protocol.
    """
    check = "route_exists"
    command = "show route" if table == "default" else "show route vrf all"
    try:
        output = run_command(node, command)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    if table != "default":
        # [text before the first VRF, name, table, name, table, ...]
        parts = re.split(r"^VRF: (\S+)[^\n]*$", output, flags=re.MULTILINE)
        output = dict(zip(parts[1::2], parts[2::2])).get(table, "")
    if re.search(
        rf"^[A-Za-z][A-Za-z0-9* ]* {re.escape(prefix)} ", output, re.MULTILINE
    ):
        return CheckResult(check, node.name, True, f"{prefix} in {table}: found")
    # A rejected command or a VRF that is not listed has neither.
    answered = "Codes:" in output or "% No matching routes found" in output
    return CheckResult(
        check,
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=answered and ipaddress.ip_network(prefix).version == 4,
    )


# ---------------------------------------------------------------------------
# Cisco EIGRP checks
# ---------------------------------------------------------------------------


# "0   10.12.11.2    Gi1    13 ...": the handle, then the neighbor's address.
_EIGRP_NEIGHBOR_ROW = re.compile(r"\s*\d+\s+(\d+\.\d+\.\d+\.\d+)\s")
_NXOS_EIGRP_HEADER = re.compile(r"IP-EIGRP neighbors for process \S+ VRF (\S+)")


def check_eigrp_neighbor_up(node: NodeInfo, neighbor: str, vrf: str) -> CheckResult:
    """Check that an IPv4 EIGRP neighbor is in the neighbor table of a VRF.

    *vrf* is ``default`` for the global table. IOS-XE is asked about the one
    VRF. NX-OS lists every VRF, each table headed by its process and VRF.
    """
    check = "eigrp_neighbor_up"
    if node.profile.name == "iosxe":
        in_vrf = "" if vrf == "default" else f"vrf {vrf} "
        command = f"show ip eigrp {in_vrf}neighbors"
    elif node.profile.name == "nx":
        command = "show ip eigrp neighbors vrf all"
    else:
        return CheckResult(
            check,
            node.name,
            False,
            f"{check} is not implemented for {node.profile.name}",
        )
    try:
        output = run_command(node, command)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    listed = []
    # IOS-XE's command selects the VRF, so every row it prints is in it.
    table_vrf = vrf
    for line in output.splitlines():
        header = _NXOS_EIGRP_HEADER.match(line)
        if header:
            table_vrf = header.group(1)
            continue
        row = _EIGRP_NEIGHBOR_ROW.match(line)
        if row and table_vrf == vrf:
            listed.append(row.group(1))
    return CheckResult(
        check,
        node.name,
        neighbor in listed,
        f"{neighbor} in vrf {vrf}: neighbors listed {listed}",
    )


def _aoscx_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check AOS-CX administrative and link state for an interface."""
    try:
        output = run_command(node, f"show interface {interface}")
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")

    if f"Interface {interface} is up" in output and "Admin state is up" in output:
        return CheckResult("interface_up", node.name, True, f"{interface}: up")
    return CheckResult("interface_up", node.name, False, f"{interface}: not up")


def _aoscx_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that an AOS-CX route is installed in the requested VRF."""
    try:
        output = run_command(node, "show ip route")
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")

    if prefix in output and "VRF: " + table in output:
        return CheckResult("route_exists", node.name, True, f"{prefix}: found")
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix}: not found",
        negative=ipaddress.ip_network(prefix).version == 4
        and f"VRF: {table}" in output,
    )


def _sros_check_bgp_peer(node: NodeInfo, neighbor: str) -> CheckResult:
    """Check that a specific BGP peer is Established via 'show router bgp summary'.

    SR OS prints each neighbor across two lines: the peer address on its own
    line, then a line with ``<AS> <PktRcvd> <InQ> <Up/Down> <State|Rcv/Act/Sent>``.
    An established peer shows the ``Rcv/Act/Sent`` prefix counts (e.g. ``1/1/1``)
    in the state column; a non-established peer shows a state word (``Active``,
    ``Connect``, etc.).
    """
    try:
        output = run_command(node, "show router bgp summary")
    except Exception as e:
        return CheckResult(
            "bgp_peer_established", node.name, False, f"command failed: {e}"
        )

    lines = output.splitlines()
    for i, line in enumerate(lines):
        if line.strip() != neighbor:
            continue
        # The state is on the following non-empty line, last token before any
        # "(AddrFamily)" suffix.
        for follow in lines[i + 1 :]:
            tokens = follow.split()
            if not tokens:
                continue
            # Drop a trailing "(IPv4)"-style address-family marker.
            if tokens[-1].startswith("(") and len(tokens) > 1:
                tokens = tokens[:-1]
            state = tokens[-1]
            # Established peers show Rcv/Act/Sent counts like "1/1/1".
            if "/" in state and all(p.isdigit() for p in state.split("/")):
                return CheckResult(
                    "bgp_peer_established", node.name, True, f"{neighbor}: Established"
                )
            return CheckResult(
                "bgp_peer_established",
                node.name,
                False,
                f"{neighbor}: {state}",
                negative=True,
            )
        break
    return CheckResult(
        "bgp_peer_established", node.name, False, f"{neighbor}: peer not found"
    )


# ---------------------------------------------------------------------------
# Fortinet FortiOS checks
# ---------------------------------------------------------------------------


FORTIOS_POLICY_LOOKUP_RE = re.compile(r"matches policy id: (\d+)")


def fortios_policy_lookup_command(spec: dict[str, Any]) -> str:
    """The command a policy_lookup check runs."""
    return (
        f"diagnose firewall iprope lookup {spec['source']} {spec['source_port']} "
        f"{spec['destination']} {spec['destination_port']} {spec['protocol']} "
        f"{spec['interface']}"
    )


def _fortios_check_policy_lookup(node: NodeInfo, spec: dict[str, Any]) -> CheckResult:
    """Ask FortiOS which firewall policy a packet matches and check the answer.

    Runs ``diagnose firewall iprope lookup <src> <sport> <dst> <dport>
    <proto> <srcintf>``, the CLI form of the GUI's policy lookup, which
    prints ``... matches policy id: <n>``. Policy 0 is the implicit deny.
    The lookup uses the policies the kernel has installed, so a policy that
    is disabled or whose schedule is not active is not matched.

    Spec keys: interface (the ingress interface), protocol (tcp or udp),
    source, source_port, destination, destination_port, and policy (the
    expected policy id, 0 for the implicit deny).
    """
    check = "policy_lookup"
    command = fortios_policy_lookup_command(spec)
    try:
        output = run_command(node, command, vdom=spec.get("vdom"))
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")
    m = FORTIOS_POLICY_LOOKUP_RE.search(output)
    if m is None:
        return CheckResult(
            check, node.name, False, f"{command}: no policy id in output"
        )
    policy = int(m.group(1))
    expected = int(spec["policy"])
    return CheckResult(
        check,
        node.name,
        policy == expected,
        f"{command}: policy {policy}"
        + ("" if policy == expected else f", expected {expected}"),
    )


def _fortios_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that a FortiOS physical interface has status up.

    'get system interface physical' lists each port under ``==[<name>]``,
    followed by indented ``key: value`` lines.
    """
    check = "interface_up"
    try:
        output = run_command(node, "get system interface physical", fortios_global=True)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    current = None
    for line in output.splitlines():
        m = re.match(r"\s*==\[(.+)\]$", line)
        if m:
            current = m.group(1)
            continue
        m = re.match(r"\s*status: (\S+)", line)
        if m and current == interface:
            status = m.group(1)
            return CheckResult(
                check, node.name, status == "up", f"{interface}: {status}"
            )
    return CheckResult(check, node.name, False, f"{interface}: not found")


def _fortios_check_route_exists(
    node: NodeInfo, table: str, prefix: str, vdom: str | None
) -> CheckResult:
    """Check that a route to a prefix is in a FortiOS routing table.

    *table* is the VRF, ``default`` for VRF 0. Each table in 'get router
    info routing-table all' starts with ``Routing table for VRF=<vrf>``;
    VRF 0 prints as ``default(0)``. Route lines list the codes, then the
    prefix.
    """
    check = "route_exists"
    try:
        output = run_command(node, "get router info routing-table all", vdom=vdom)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    vrf = None
    table_listed = False
    for line in output.splitlines():
        m = re.match(r"Routing table for VRF=(\S+)", line)
        if m:
            vrf = m.group(1)
            table_listed |= vrf in (table, f"{table}(0)")
            continue
        if vrf in (table, f"{table}(0)") and re.match(
            rf"\S.*?\s{re.escape(prefix)}\s", line
        ):
            return CheckResult(check, node.name, True, f"{prefix} in {table}: found")
    return CheckResult(
        check,
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=table_listed and ipaddress.ip_network(prefix).version == 4,
    )


def _fortios_check_bgp_peer(
    node: NodeInfo, neighbor: str, vdom: str | None
) -> CheckResult:
    check = "bgp_peer_established"
    try:
        output = run_command(node, FORTIOS_BGP_SUMMARY_COMMAND, vdom=vdom)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")

    state = fortios_bgp_neighbor_states(output).get(neighbor)
    if state is None:
        return CheckResult(check, node.name, False, f"{neighbor}: peer not found")
    return CheckResult(
        check,
        node.name,
        state == "Established",
        f"{neighbor}: {state}",
        negative=state != "Established",
    )


# ---------------------------------------------------------------------------
# Cisco ASA checks
# ---------------------------------------------------------------------------


def _asa_check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    """Check that an ASA interface and its line protocol are up.

    ASA prints ``Interface GigabitEthernet0/0 "inside", is up, line protocol
    is up`` as the first line of ``show interface <name>``.
    """
    try:
        output = run_command(node, f"show interface {interface}")
    except Exception as e:
        return CheckResult("interface_up", node.name, False, f"command failed: {e}")
    first = output.strip().splitlines()[0].rstrip() if output.strip() else ""
    if first.startswith(f"Interface {interface} ") and first.endswith(
        "is up, line protocol is up"
    ):
        return CheckResult("interface_up", node.name, True, f"{interface}: up")
    return CheckResult("interface_up", node.name, False, f"{interface}: {first}")


def _asa_check_route_exists(node: NodeInfo, table: str, prefix: str) -> CheckResult:
    """Check that a route to a prefix exists in the ASA routing table.

    Only the global table (``default``) is supported. ASA prints ``Routing
    entry for <prefix>`` for an installed route, as IOS does.
    """
    if table != "default":
        return CheckResult(
            "route_exists", node.name, False, f"ASA table {table} is not supported"
        )
    network = ipaddress.ip_network(prefix)
    command = f"show route {network.network_address} {network.netmask}"
    try:
        output = run_command(node, command)
    except Exception as e:
        return CheckResult("route_exists", node.name, False, f"command failed: {e}")
    if f"Routing entry for {network.network_address} {network.netmask}" in output:
        return CheckResult(
            "route_exists", node.name, True, f"{prefix} in {table}: found"
        )
    return CheckResult(
        "route_exists",
        node.name,
        False,
        f"{prefix} in {table}: not found",
        negative=re.search(r"% (Network|Subnet) not in table", output) is not None,
    )


@dataclass
class AsaPacketTracerPhase:
    """One phase of ASA packet-tracer output."""

    type: str
    result: str
    config: list[str]


def parse_asa_packet_tracer(output: str) -> tuple[str, list[AsaPacketTracerPhase]]:
    """Parse ASA packet-tracer output into its final action and its phases.

    The action is the value of the last ``Action:`` line (``allow`` or
    ``drop``), or "" if there is none.
    """
    phases: list[AsaPacketTracerPhase] = []
    action = ""
    current: AsaPacketTracerPhase | None = None
    in_config = False
    for raw in output.splitlines():
        line = raw.strip()
        if line.startswith("Phase:"):
            current = AsaPacketTracerPhase("", "", [])
            phases.append(current)
            in_config = False
        elif line.startswith("Action:"):
            action = line.split(":", 1)[1].strip()
            current = None
            in_config = False
        elif line == "Result:":
            # A bare "Result:" opens the summary that follows the phases.
            current = None
            in_config = False
        elif current is None:
            continue
        elif line.startswith("Type:"):
            current.type = line.split(":", 1)[1].strip()
        elif line.startswith("Result:"):
            current.result = line.split(":", 1)[1].strip()
        elif line.startswith("Config:"):
            in_config = True
        elif line.startswith("Additional Information:"):
            in_config = False
        elif in_config and line:
            current.config.append(line)
    return action, phases


def asa_packet_tracer_command(spec: dict[str, Any]) -> str:
    """The command a packet_tracer check runs."""
    if spec["protocol"] == "icmp":
        return (
            f"packet-tracer input {spec['interface']} icmp {spec['source']} "
            f"{spec['icmp_type']} {spec['icmp_code']} {spec['destination']}"
        )
    return (
        f"packet-tracer input {spec['interface']} {spec['protocol']} "
        f"{spec['source']} {spec['source_port']} "
        f"{spec['destination']} {spec['destination_port']}"
    )


def _asa_check_packet_tracer(node: NodeInfo, spec: dict[str, Any]) -> CheckResult:
    """Run ASA packet-tracer for one packet and check the device's verdict.

    Spec keys: interface (nameif), protocol (tcp, udp or icmp), source,
    destination, action (allow or drop), and optionally rule: an ACL line
    that must appear in the Config of an ACCESS-LIST phase, i.e. the rule the
    device says decided the packet. For tcp and udp, source_port and
    destination_port; for icmp, icmp_type and icmp_code, which packet-tracer
    takes between the source and the destination.
    """
    check = "packet_tracer"
    command = asa_packet_tracer_command(spec)
    try:
        output = run_command(node, command)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")
    action, phases = parse_asa_packet_tracer(output)
    problems = []
    if action != spec["action"]:
        problems.append(f"action {action or 'missing'}, expected {spec['action']}")
    rule = spec.get("rule")
    if rule is not None:
        acl_lines = [c for p in phases if p.type == "ACCESS-LIST" for c in p.config]
        if rule not in acl_lines:
            problems.append(f"rule {rule!r} not in ACL phases {acl_lines}")
    if problems:
        return CheckResult(check, node.name, False, f"{command}: {'; '.join(problems)}")
    return CheckResult(check, node.name, True, f"{command}: {action}")


# ---------------------------------------------------------------------------
# BGP route attributes
# ---------------------------------------------------------------------------


@dataclass
class BgpAttributes:
    """Attributes of a BGP path, as the device prints them.

    An attribute the device does not print is None. as_path is "" for an
    empty path, and communities holds standard communities only.
    """

    as_path: str
    local_preference: int | None
    med: int | None
    communities: list[str]
    origin: str | None


_BGP_ORIGIN_CODES = {"I": "igp", "E": "egp", "?": "incomplete"}


def _optional_int(value: Any) -> int | None:
    return None if value is None else int(value)


def _junos_bgp_best_path(
    node: NodeInfo, table: str, prefix: str
) -> BgpAttributes | None:
    output = run_command(
        node, f"show route table {table} {prefix} exact detail | display json"
    )
    # Junos lists a prefix's BGP paths best first, whether or not BGP is the
    # active protocol.
    entry = next(
        (
            entry
            for t in json.loads(output)["route-information"][0].get("route-table", [])
            if t["table-name"][0]["data"] == table
            for rt in t.get("rt", [])
            for entry in rt["rt-entry"]
            if entry["protocol-name"][0]["data"] == "BGP"
        ),
        None,
    )
    if entry is None:
        return None
    attrs = entry["bgp-path-attributes"][0]
    # "64500 64501 I": the path, then the origin code.
    *asns, code = attrs["attr-as-path-effective"][0]["attr-value"][0]["data"].split()
    local_preference = entry.get("local-preference")
    med = entry.get("metric")
    # Extended communities are under their own key.
    communities = entry.get("communities", [{}])[0].get("community", [])
    return BgpAttributes(
        as_path=" ".join(asns),
        local_preference=_optional_int(
            local_preference[0]["data"] if local_preference else None
        ),
        med=_optional_int(med[0]["data"] if med else None),
        communities=[
            c["data"] for c in communities if not c["data"].startswith("large:")
        ],
        origin=_BGP_ORIGIN_CODES[code],
    )


def _frr_bgp_best_path(node: NodeInfo, table: str, prefix: str) -> BgpAttributes | None:
    family = "ipv6" if ":" in prefix else "ipv4"
    output = run_command(
        node, f"vtysh -c 'show bgp vrf {table} {family} unicast {prefix} json'"
    )
    # FRR prints no "paths" for a missing prefix or VRF.
    path = next(
        (
            p
            for p in json.loads(output).get("paths", [])
            if p.get("bestpath", {}).get("overall")
        ),
        None,
    )
    if path is None:
        return None
    as_path = path["aspath"]["string"]
    community = path.get("community")
    return BgpAttributes(
        as_path="" if as_path == "Local" else as_path,
        local_preference=path.get("locPrf"),
        med=path.get("metric"),
        # "list" spells well-known communities differently ("noExport").
        communities=community["string"].split() if community else [],
        origin=path["origin"].lower(),
    )


def _arista_bgp_best_path(
    node: NodeInfo, table: str, prefix: str
) -> BgpAttributes | None:
    family = "ipv6" if ":" in prefix else "ipv4"
    # Only the detail form has communities.
    output = run_command(
        node, f"show bgp {family} unicast {prefix} detail vrf {table} | json"
    )
    entries = json.loads(output)["vrfs"].get(table, {}).get("bgpRouteEntries", {})
    path = next(
        (
            p
            for p in entries.get(prefix, {}).get("bgpRoutePaths", [])
            if p["routeType"]["active"]
        ),
        None,
    )
    if path is None:
        return None
    # The path may end in the origin code, as in "65001 i".
    asns = path["asPathEntry"]["asPath"].split()
    if asns and asns[-1] in ("i", "e", "?"):
        asns.pop()
    return BgpAttributes(
        as_path=" ".join(asns),
        local_preference=path.get("localPreference"),
        med=path.get("med"),
        communities=path["routeDetail"]["communityList"],
        origin=path["routeDetail"]["origin"].lower(),
    )


def _iosxe_bgp_best_path(
    node: NodeInfo, table: str, prefix: str
) -> BgpAttributes | None:
    ipv6 = ":" in prefix
    if table != "default":
        family = "vpnv6" if ipv6 else "vpnv4"
        command = f"show bgp {family} unicast vrf {table} {prefix}"
        if not ipv6:
            command = f"show ip bgp vpnv4 vrf {table} {prefix}"
    elif ipv6:
        command = f"show bgp ipv6 unicast {prefix}"
    else:
        command = f"show ip bgp {prefix}"
    paths = parse_show_bgp_detail(run_command(node, command))
    path = next((p for p in paths if p.best), None)
    if path is None:
        return None
    return BgpAttributes(
        as_path=path.as_path,
        local_preference=path.local_preference,
        med=path.metric,
        communities=list(path.communities),
        origin=path.origin,
    )


_BGP_BEST_PATH_FUNCTIONS = {
    "junos": _junos_bgp_best_path,
    "frr": _frr_bgp_best_path,
    "arista": _arista_bgp_best_path,
    "iosxe": _iosxe_bgp_best_path,
}


def check_bgp_route_attributes(node: NodeInfo, spec: dict[str, Any]) -> CheckResult:
    """Check the attributes of the best BGP path for a prefix.

    Spec keys: table (as for route_next_hops), prefix, and at least one of
    as_path (space-separated ASNs as the device prints them, "" for an empty
    path), local_preference, med, communities (the path's standard
    communities, all of them, in any order), and origin (igp, egp, or
    incomplete).
    """
    check = "bgp_route_attributes"
    best_path = _BGP_BEST_PATH_FUNCTIONS.get(node.profile.name)
    if best_path is None:
        return CheckResult(
            check,
            node.name,
            False,
            f"{check} is not implemented for {node.profile.name}",
        )
    attributes = {f.name for f in fields(BgpAttributes)}
    expected = {
        k: v
        for k, v in spec.items()
        if k not in ("type", "node", "description", "table", "prefix")
    }
    unknown = sorted(expected.keys() - attributes)
    if unknown or not expected:
        problem = f"unknown keys {unknown}" if unknown else "no attribute to check"
        return CheckResult(check, node.name, False, problem)

    prefix = spec["prefix"]
    try:
        path = best_path(node, spec["table"], prefix)
    except Exception as e:
        return CheckResult(check, node.name, False, f"command failed: {e}")
    if path is None:
        return CheckResult(check, node.name, False, f"{prefix}: no best BGP path")

    actual = asdict(path)
    actual["communities"] = sorted(path.communities)
    if "as_path" in expected:
        # YAML reads a one-ASN path as an int.
        expected["as_path"] = str(expected["as_path"])
    if "communities" in expected:
        expected["communities"] = sorted(expected["communities"])
    detail = (
        f"{prefix}: as_path '{path.as_path}', "
        f"local_preference {path.local_preference}, med {path.med}, "
        f"communities {actual['communities']}, origin {path.origin}"
    )
    passed = all(actual[k] == v for k, v in expected.items())
    return CheckResult(check, node.name, passed, detail)


# ---------------------------------------------------------------------------
# Command output
# ---------------------------------------------------------------------------


# How much of a command's output a failed command_output check quotes.
COMMAND_OUTPUT_DETAIL_CHARS = 500


def check_command_output(node: NodeInfo, spec: dict[str, Any]) -> CheckResult:
    """Check what a command prints, on any vendor.

    Spec keys: command, matches (regular expressions that must each be found
    in the output), and optionally excludes (ones that must not be found).
    ^ and $ match at each line. matches must not be empty, so that a command
    the device rejects does not pass for lack of an excluded expression.
    """
    check = "command_output"

    def failed(detail: str) -> CheckResult:
        return CheckResult(check, node.name, False, detail)

    known = {"type", "node", "description", "command", "matches", "excludes", "vdom"}
    unknown = sorted(spec.keys() - known)
    if unknown:
        return failed(f"unknown keys {unknown}")
    command = spec.get("command")
    if not isinstance(command, str) or not command.strip():
        return failed("command must be a non-empty string")
    matches = spec.get("matches")
    excludes = spec.get("excludes", [])
    # A string is rejected here: iterating over one would search for each of
    # its characters.
    if not isinstance(matches, list) or not matches or not _all_expressions(matches):
        return failed("matches must be a non-empty list of regular expressions")
    if not isinstance(excludes, list) or not _all_expressions(excludes):
        return failed("excludes must be a list of regular expressions")
    patterns: dict[str, re.Pattern[str]] = {}
    for expression in matches + excludes:
        try:
            patterns[expression] = re.compile(expression, re.MULTILINE)
        except re.error as e:
            return failed(f"invalid expression {expression!r}: {e}")

    try:
        output = run_command(node, command, vdom=spec.get("vdom"))
    except Exception as e:
        return failed(f"command failed: {e}")
    problems = [
        f"not found: {m!r}" for m in matches if not patterns[m].search(output)
    ] + [f"excluded but found: {x!r}" for x in excludes if patterns[x].search(output)]
    if problems:
        return failed(
            f"{command}: {'; '.join(problems)}; output:\n"
            f"{output[:COMMAND_OUTPUT_DETAIL_CHARS]}"
        )
    return CheckResult(check, node.name, True, f"{command}: as expected")


def _all_expressions(values: list[Any]) -> bool:
    return all(isinstance(v, str) and v for v in values)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------


def _not_implemented(check_type: str, node: NodeInfo) -> CheckResult:
    return CheckResult(
        check_type,
        node.name,
        False,
        f"{check_type} is not implemented for {node.profile.name}",
    )


def check_interface_up(node: NodeInfo, interface: str) -> CheckResult:
    if node.profile.name == "aoscx":
        return _aoscx_check_interface_up(node, interface)
    if node.profile.name == "sonic":
        return _sonic_check_interface_up(node, interface)
    if node.profile.name == "frr":
        return _frr_check_interface_up(node, interface)
    if node.profile.name == "arista":
        return _arista_check_interface_up(node, interface)
    if node.profile.name == "sros":
        return _sros_check_interface_up(node, interface)
    if node.profile.name == "iosxe":
        return _iosxe_check_interface_up(node, interface)
    if node.profile.name == "fortios":
        return _fortios_check_interface_up(node, interface)
    if node.profile.name == "asa":
        return _asa_check_interface_up(node, interface)
    if node.profile.name == "nx":
        return _nxos_check_interface_up(node, interface)
    if node.profile.name == "iosxr":
        return _iosxr_check_interface_up(node, interface)
    if node.profile.name == "junos":
        return _junos_check_interface_up(node, interface)
    return _not_implemented("interface_up", node)


def check_route_exists(
    node: NodeInfo, table: str, prefix: str, vdom: str | None = None
) -> CheckResult:
    if node.profile.name == "aoscx":
        return _aoscx_check_route_exists(node, table, prefix)
    if node.profile.name in ("sonic", "frr"):
        return _frr_check_route_exists(node, table, prefix)
    if node.profile.name == "arista":
        return _arista_check_route_exists(node, table, prefix)
    if node.profile.name == "nx":
        return _nxos_check_route_exists(node, table, prefix)
    if node.profile.name == "iosxe":
        return _iosxe_check_route_exists(node, table, prefix)
    if node.profile.name == "sros":
        return _sros_check_route_exists(node, table, prefix)
    if node.profile.name == "fortios":
        return _fortios_check_route_exists(node, table, prefix, vdom)
    if node.profile.name == "asa":
        return _asa_check_route_exists(node, table, prefix)
    if node.profile.name == "iosxr":
        return _iosxr_check_route_exists(node, table, prefix)
    if node.profile.name == "junos":
        return _junos_check_route_exists(node, table, prefix)
    return _not_implemented("route_exists", node)


def check_bgp_peer_established(
    node: NodeInfo, neighbor: str, vdom: str | None = None
) -> CheckResult:
    if node.profile.name in ("sonic", "frr"):
        return _frr_check_bgp_peer(node, neighbor)
    if node.profile.name == "arista":
        return _arista_check_bgp_peer(node, neighbor)
    if node.profile.name == "sros":
        return _sros_check_bgp_peer(node, neighbor)
    if node.profile.name == "nx":
        return _nxos_check_bgp_peer(node, neighbor)
    if node.profile.name == "iosxe":
        return _cisco_check_bgp_peer(node, neighbor, (IOSXE_BGP_NEIGHBOR_COMMAND,))
    if node.profile.name == "iosxr":
        return _cisco_check_bgp_peer(node, neighbor, _IOSXR_BGP_NEIGHBOR_COMMANDS)
    if node.profile.name == "asa":
        return _cisco_check_bgp_peer(node, neighbor, (ASA_BGP_NEIGHBOR_COMMAND,))
    if node.profile.name == "fortios":
        return _fortios_check_bgp_peer(node, neighbor, vdom)
    if node.profile.name == "junos":
        return _junos_check_bgp_peer(node, neighbor)
    return _not_implemented("bgp_peer_established", node)


def _negated(check_type: str, result: CheckResult) -> CheckResult:
    """The check that passes when a lookup's answer is negative."""
    detail = result.detail
    if not result.passed and not result.negative:
        detail = f"cannot tell: {detail}"
    return CheckResult(check_type, result.node, result.negative, detail)


def check_route_absent(
    node: NodeInfo, table: str, prefix: str, vdom: str | None = None
) -> CheckResult:
    """Check that the device answers that it has no route to prefix."""
    return _negated("route_absent", check_route_exists(node, table, prefix, vdom))


def check_bgp_peer_not_established(
    node: NodeInfo, neighbor: str, vdom: str | None = None
) -> CheckResult:
    """Check that a BGP peer is configured and not Established."""
    result = check_bgp_peer_established(node, neighbor, vdom)
    return _negated("bgp_peer_not_established", result)


def check_route_next_hops(
    node: NodeInfo,
    table: str,
    prefix: str,
    next_hops: list[str],
    metric: int | None,
) -> CheckResult:
    if node.profile.name in ("sonic", "frr"):
        return _frr_check_route_next_hops(node, table, prefix, next_hops, metric)
    if node.profile.name == "arista":
        return _arista_check_route_next_hops(node, table, prefix, next_hops, metric)
    if node.profile.name == "nx":
        return _nxos_check_route_next_hops(node, table, prefix, next_hops, metric)
    if node.profile.name == "junos":
        return _junos_check_route_next_hops(node, table, prefix, next_hops, metric)
    if node.profile.name == "iosxe":
        return _iosxe_check_route_next_hops(node, table, prefix, next_hops, metric)
    return _not_implemented("route_next_hops", node)


CHECK_FUNCTIONS = {
    "interface_up": lambda node, spec: check_interface_up(node, spec["interface"]),
    "route_exists": lambda node, spec: check_route_exists(
        node, spec["table"], spec["prefix"], spec.get("vdom")
    ),
    "bgp_peer_established": lambda node, spec: check_bgp_peer_established(
        node, spec["neighbor"], spec.get("vdom")
    ),
    "eigrp_neighbor_up": lambda node, spec: check_eigrp_neighbor_up(
        node, spec["neighbor"], spec.get("vrf", "default")
    ),
    "route_absent": lambda node, spec: check_route_absent(
        node, spec["table"], spec["prefix"], spec.get("vdom")
    ),
    "bgp_peer_not_established": lambda node, spec: check_bgp_peer_not_established(
        node, spec["neighbor"], spec.get("vdom")
    ),
    "bgp_route_attributes": check_bgp_route_attributes,
    "command_output": check_command_output,
    "route_next_hops": lambda node, spec: check_route_next_hops(
        node, spec["table"], spec["prefix"], spec["next_hops"], spec.get("metric")
    ),
    "commit_check_rejects": lambda node, spec: _check_commit_rejects(
        node, spec["config_lines"], spec.get("expected_error")
    ),
    "commit_check_accepts": lambda node, spec: _check_commit_accepts(
        node, spec["config_lines"]
    ),
    "bgp_update_next_hops": lambda node, spec: _junos_check_bgp_update_next_hops(
        node,
        spec["neighbor"],
        spec["prefix"],
        spec["trace_file"],
        spec["next_hops"],
        spec["link_local"],
    ),
    "packet_tracer": lambda node, spec: (
        _asa_check_packet_tracer(node, spec)
        if node.profile.name == "asa"
        else CheckResult(
            "packet_tracer",
            node.name,
            False,
            f"packet_tracer is not implemented for {node.profile.name}",
        )
    ),
    "policy_lookup": lambda node, spec: (
        _fortios_check_policy_lookup(node, spec)
        if node.profile.name == "fortios"
        else CheckResult(
            "policy_lookup",
            node.name,
            False,
            f"policy_lookup is not implemented for {node.profile.name}",
        )
    ),
    "stp_port_type": lambda node, spec: _nxos_check_stp_port_type(
        node, spec["interface"], spec["port_type"]
    ),
    "bgp_peer_bufsize": lambda node, spec: _junos_check_bgp_peer_bufsize(
        node, spec["neighbor"], spec["receive_buffer"], spec["send_buffer"]
    ),
    "bgp_active_path": lambda node, spec: _junos_check_bgp_active_path(
        node,
        spec["table"],
        spec["prefix"],
        spec["originator_id"],
        spec.get("inactive_reason"),
    ),
}


# The checks that take a FortiOS VDOM in a "vdom" key.
VDOM_CHECK_TYPES = frozenset(
    {
        "bgp_peer_established",
        "bgp_peer_not_established",
        "command_output",
        "policy_lookup",
        "route_absent",
        "route_exists",
    }
)


def _vdom_problem(node: NodeInfo, spec: dict[str, Any]) -> str | None:
    """What is wrong with a check's ``vdom``, if anything."""
    if "vdom" not in spec:
        return None
    if spec["type"] not in VDOM_CHECK_TYPES:
        return f"{spec['type']} takes no vdom"
    if node.profile.name != "fortios":
        return f"vdom is for FortiOS, not {node.profile.name}"
    if not isinstance(spec["vdom"], str) or not spec["vdom"]:
        return "vdom must be a non-empty string"
    return None


def _run_check(nodes: list[NodeInfo], spec: dict[str, Any]) -> CheckResult:
    """Run one check."""
    check_type = spec["type"]
    node_name = spec["node"]

    node = _find_node(nodes, node_name)
    if node is None:
        return CheckResult(check_type, node_name, False, "node not found")

    fn = CHECK_FUNCTIONS.get(check_type)
    if fn is None:
        return CheckResult(
            check_type, node_name, False, f"unknown check type: {check_type}"
        )

    if problem := _vdom_problem(node, spec):
        return CheckResult(
            check_type, node_name, False, problem, spec.get("description", "")
        )

    result = fn(node, spec)
    result.description = spec.get("description", "")
    return result


def run_checks(
    nodes: list[NodeInfo], checks: list[dict[str, Any]]
) -> list[CheckResult]:
    """Run all checks and return results."""
    return [_run_check(nodes, spec) for spec in checks]


def format_result(result: CheckResult) -> str:
    """One line of output for a check's result."""
    marker = "PASS" if result.passed else "FAIL"
    desc = f" ({result.description})" if result.description else ""
    return f"  [{marker}] {result.node}: {result.check_type}{desc} - {result.detail}"


# Seconds that wait_for_checks pauses between two rounds.
WAIT_INTERVAL_SECONDS = 20


def _attempt_check(nodes: list[NodeInfo], spec: dict[str, Any]) -> CheckResult:
    """Run one check, turning an exception into a failure.

    A device that is still converging can print output that a check does not
    expect.
    """
    try:
        return _run_check(nodes, spec)
    except Exception as e:
        return CheckResult(
            spec["type"],
            spec["node"],
            False,
            f"{type(e).__name__}: {e}",
            spec.get("description", ""),
        )


def wait_for_checks(
    nodes: list[NodeInfo], checks: list[dict[str, Any]], timeout: int
) -> list[CheckResult]:
    """Run all checks, round after round, until a round in which all pass.

    Stops after timeout seconds, and runs at least one round. Prints the
    results of the first round, then each result that changed between pass
    and fail. Returns the last round's results.
    """
    deadline = time.monotonic() + timeout
    previous: list[CheckResult] = []
    while True:
        results = [_attempt_check(nodes, spec) for spec in checks]
        for i, result in enumerate(results):
            if not previous or result.passed != previous[i].passed:
                print(format_result(result), flush=True)
        remaining = deadline - time.monotonic()
        if all(r.passed for r in results) or remaining <= 0:
            return results
        previous = results
        time.sleep(min(WAIT_INTERVAL_SECONDS, remaining))
