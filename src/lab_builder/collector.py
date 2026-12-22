"""Collect show command outputs from containerlab nodes."""

from __future__ import annotations

import json
import re
from pathlib import Path

from netmiko import BaseConnection

from lab_builder.config import DynamicCommandGroup, command_to_filename
from lab_builder.device import connect
from lab_builder.models import CollectedData, NodeInfo


def collect_node(node: NodeInfo, output_dir: Path) -> CollectedData:
    """Collect all show commands from a single node.

    Saves each command output to a file matching the lab-validation naming convention.
    First runs the profile's static ``show_commands``, then expands any
    ``dynamic_command_groups`` (device-driven per-instance state, e.g. SR OS
    VPRNs) into concrete commands and collects those too. All commands share
    one SSH session.
    """
    node_dir = output_dir / node.name
    node_dir.mkdir(parents=True, exist_ok=True)

    result = CollectedData(node=node.name, output_dir=node_dir)

    try:
        conn = connect(node)
    except Exception as e:
        result.errors.append(f"connect: {e}")
        print(f"  {node.name}: FAILED to connect - {e}")
        return result

    try:
        for command in node.profile.session_commands:
            try:
                conn.send_command(command, read_timeout=60)
            except Exception as e:
                result.errors.append(f"{command}: {e}")
                print(f"  {node.name}: FAILED {command} - {e}")
                return result

        if node.profile.vdom_commands and _fortios_multi_vdom(conn):
            _collect_fortios_vdoms(conn, node, node_dir, result)
            return result

        for command in node.profile.show_commands:
            _collect_command(conn, node, node_dir, command, result)

        for group in node.profile.dynamic_command_groups:
            for command in _expand_dynamic_group(conn, node, group, result):
                _collect_command(conn, node, node_dir, command, result)
    finally:
        conn.disconnect()

    return result


def _collect_command(
    conn: BaseConnection,
    node: NodeInfo,
    node_dir: Path,
    command: str,
    result: CollectedData,
    filename: str | None = None,
    expect_string: str | None = None,
) -> str | None:
    """Run one command, write its output, and record it. Returns the output.

    *filename* defaults to the command's conventional filename.
    *expect_string* is the prompt to wait for when it is not the base
    prompt, e.g. inside a FortiOS config context.
    """
    filename = filename or command_to_filename(command)
    filepath = node_dir / filename
    try:
        if expect_string is None:
            output = conn.send_command(command, read_timeout=60)
        else:
            output = conn.send_command(
                command, read_timeout=60, expect_string=expect_string
            )
        assert isinstance(output, str)
        filepath.write_text(output)
        result.files.append(filename)
        print(f"  {node.name}: collected {filename}")
        return output
    except Exception as e:
        error_msg = f"{command}: {e}"
        result.errors.append(error_msg)
        print(f"  {node.name}: FAILED {filename} - {e}")
        return None


FORTIOS_MULTI_VDOM = "Virtual domain configuration: multiple"

# 'get system vdom-property' starts each VDOM with '== [ <name> ]'.
_FORTIOS_VDOM_HEADER = re.compile(r"^== \[ (\S+) \]", re.MULTILINE)


def _fortios_multi_vdom(conn: BaseConnection) -> bool:
    output = conn.send_command("get system status", read_timeout=60)
    assert isinstance(output, str)
    return FORTIOS_MULTI_VDOM in output


def _collect_fortios_vdoms(
    conn: BaseConnection, node: NodeInfo, node_dir: Path, result: CollectedData
) -> None:
    """Collect a FortiGate in multi-VDOM mode.

    Routing commands work only inside a VDOM and interface commands only
    under config global, so those run in their context. Each VDOM's
    output goes to vdom_<name>_<command>.txt. The rest of show_commands,
    such as show, run at the top level as usual.
    """
    profile = node.profile
    scoped = set(profile.global_commands) | set(profile.vdom_commands)
    for command in profile.show_commands:
        if command not in scoped:
            _collect_command(conn, node, node_dir, command, result)

    # The prompt inside a context, e.g. 'fgt (root) #'.
    in_context = rf"{re.escape(conn.base_prompt.strip())} \([^)]*\) #"
    conn.send_command_timing("config global")
    for command in profile.global_commands:
        _collect_command(
            conn, node, node_dir, command, result, expect_string=in_context
        )
    vdoms = _FORTIOS_VDOM_HEADER.findall(
        conn.send_command("get system vdom-property", expect_string=in_context)
    )
    conn.send_command_timing("end")
    print(f"  {node.name}: VDOMs {vdoms}")

    for vdom in vdoms:
        conn.send_command_timing("config vdom")
        conn.send_command_timing(f"edit {vdom}")
        for command in profile.vdom_commands:
            _collect_command(
                conn,
                node,
                node_dir,
                command,
                result,
                filename=f"vdom_{vdom}_{command_to_filename(command)}",
                expect_string=in_context,
            )
        conn.send_command_timing("end")


def _expand_dynamic_group(
    conn: BaseConnection,
    node: NodeInfo,
    group: DynamicCommandGroup,
    result: CollectedData,
) -> list[str]:
    """Run a group's discovery command and expand its templates per instance.

    The discovery command's output is saved like any other (so the raw
    enumeration is part of the snapshot), then parsed for instance names. Each
    name is substituted into every command template. A discovery failure or an
    empty/unparseable result yields no expanded commands -- a node with no such
    instances simply collects nothing extra.
    """
    node_dir = result.output_dir
    output = _collect_command(conn, node, node_dir, group.discovery_command, result)
    if output is None:
        return []

    names = _parse_instance_names(output, group)
    if names:
        label = group.discovery_json_key or group.discovery_command
        print(f"  {node.name}: discovered {label} {names}")

    commands: list[str] = []
    for name in names:
        for template in group.command_templates:
            commands.append(template.format(name=name))
    return commands


def _parse_instance_names(output: str, group: DynamicCommandGroup) -> list[str]:
    """Extract instance names from a discovery command's output.

    Uses ``group.discovery_regex`` on text output when set, else JSON.
    """
    if group.discovery_regex:
        return re.findall(group.discovery_regex, output, re.MULTILINE)
    try:
        obj = json.loads(output)
    except json.JSONDecodeError:
        return []
    entries = obj.get(group.discovery_json_key, []) if isinstance(obj, dict) else []
    names: list[str] = []
    for entry in entries:
        if isinstance(entry, dict) and group.name_field in entry:
            names.append(entry[group.name_field])
    return names


def collect_all(nodes: list[NodeInfo], output_dir: Path) -> list[CollectedData]:
    """Collect show commands from all nodes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Collecting show commands into {output_dir}/")

    results = []
    for node in nodes:
        print(f"Collecting from {node.name} ({node.management_ip})...")
        result = collect_node(node, output_dir)
        results.append(result)

    total_files = sum(len(r.files) for r in results)
    total_errors = sum(len(r.errors) for r in results)
    print(f"Collection complete: {total_files} files, {total_errors} errors")

    return results
