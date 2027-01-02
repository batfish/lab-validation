"""Collect show command outputs from containerlab nodes."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from netmiko import BaseConnection

from lab_builder.config import DynamicCommandGroup, command_to_filename
from lab_builder.device import (
    FORTIOS_VDOM_HEADER,
    KEEP_BYTES,
    connect,
    fortios_multi_vdom,
    send_wrapped_command,
)
from lab_builder.models import CollectedData, NodeInfo
from lab_builder.validate import (
    asa_packet_tracer_command,
    fortios_policy_lookup_command,
)

# Times a command is run before its bad output is reported as an error.
COMMAND_ATTEMPTS = 3

# The routing-engine banner that some Junos platforms print after a command's
# output, such as {master:0}.
_JUNOS_RE_BANNER = re.compile(r"\{(?:master|backup|linecard)(?::\d+)?\}\s*\Z")

# What Junos says when a "show route table" names a table that it does not have.
_JUNOS_NO_TABLE = "No routing tables matching specification."


class _Session:
    """An SSH session with a node that can be reopened.

    netmiko can lose track of a session, after which a command returns nothing
    or another command's output. reconnect() opens a new one and puts it back
    in the state the old one was in: the profile's session commands, then the
    CLI context entered with enter_context().
    """

    def __init__(self, node: NodeInfo) -> None:
        self.node = node
        self._context: list[str] = []
        self.conn: BaseConnection = connect(node, encoding=KEEP_BYTES)
        # False while a reconnect() is incomplete.
        self.ready = True

    def start(self) -> None:
        for command in self.node.profile.session_commands:
            try:
                self.conn.send_command(command, read_timeout=60)
            except Exception as e:
                raise RuntimeError(f"{command}: {e}") from e

    def enter_context(self, *commands: str) -> None:
        for command in commands:
            self.conn.send_command_timing(command)
            self._context.append(command)

    def leave_context(self) -> None:
        self.conn.send_command_timing("end")
        self._context = []

    def reconnect(self) -> None:
        self.ready = False
        self.conn.disconnect()
        self.conn = connect(self.node, encoding=KEEP_BYTES)
        self.start()
        for command in self._context:
            self.conn.send_command_timing(command)
        self.ready = True

    def close(self) -> None:
        self.conn.disconnect()


# The checks whose command is collected without being listed, by check type:
# the vendor profile that implements the check and the command it runs.
_CHECK_COMMANDS = {
    "packet_tracer": ("asa", asa_packet_tracer_command),
    "policy_lookup": ("fortios", fortios_policy_lookup_command),
}


@dataclass(frozen=True)
class ExtraCommand:
    """A command that a lab adds to a node's profile."""

    command: str
    # The FortiOS VDOM to run it in.
    vdom: str | None = None

    @property
    def filename(self) -> str:
        filename = command_to_filename(self.command)
        return filename if self.vdom is None else _vdom_filename(self.vdom, filename)

    def __str__(self) -> str:
        return (
            self.command if self.vdom is None else f"vdom {self.vdom}: {self.command}"
        )


def _vdom_filename(vdom: str, filename: str) -> str:
    return f"vdom_{vdom}_{filename}"


def load_extra_commands(
    topology_file: Path, nodes: list[NodeInfo]
) -> dict[str, list[ExtraCommand]]:
    """The commands a lab adds to its nodes' profiles, by node name.

    Read from the checks.yaml beside the topology: the commands of its
    packet_tracer and policy_lookup checks, and the entries of its top-level
    ``collect`` list, each a ``node``, a ``command``, and on FortiOS
    optionally a ``vdom``.

    Raises ValueError, with a line for each bad ``vdom`` or ``collect`` entry,
    when a ``vdom`` is not a name or is on another vendor's node, and when an
    entry names a node that is not in the topology or a filename that is
    already taken on the node. Names taken by a dynamic command group are
    known only during the collection (see collect_node).
    """
    checks_file = topology_file.parent / "checks.yaml"
    if not checks_file.is_file():
        return {}
    data: dict[str, Any] = yaml.safe_load(checks_file.read_text()) or {}
    by_name = {node.name: node for node in nodes}

    # Node name -> filename -> command.
    extra: dict[str, dict[str, ExtraCommand]] = {}
    errors = []
    for spec in data.get("checks") or []:
        if spec["type"] not in _CHECK_COMMANDS:
            continue
        vendor, build_command = _CHECK_COMMANDS[spec["type"]]
        node = by_name.get(spec["node"])
        if node is None or node.profile.name != vendor:
            continue
        command = build_command(spec)
        if problem := _vdom_problem(node, spec):
            errors.append(f"{node.name}: {command}: {problem}")
            continue
        added = ExtraCommand(command, spec.get("vdom"))
        extra.setdefault(node.name, {})[added.filename] = added

    listed: set[tuple[str, str]] = set()
    for entry in data.get("collect") or []:
        name, command = entry["node"], entry["command"]
        node = by_name.get(name)
        if node is None:
            errors.append(f"{name}: {command}: no such node in the topology")
            continue
        if problem := _vdom_problem(node, entry):
            errors.append(f"{name}: {command}: {problem}")
            continue
        added = ExtraCommand(command, entry.get("vdom"))
        filename = added.filename
        commands = extra.setdefault(name, {})
        # An entry may repeat a check's command, which is then collected once.
        if (
            filename in _profile_filenames(node, added.vdom)
            or (name, filename) in listed
            or commands.get(filename, added) != added
        ):
            errors.append(f"{name}: {command}: {filename} is already taken")
        listed.add((name, filename))
        commands[filename] = added

    if errors:
        raise ValueError("\n".join(errors))
    return {name: list(commands.values()) for name, commands in extra.items()}


def _vdom_problem(node: NodeInfo, spec: Mapping[str, Any]) -> str | None:
    """What is wrong with the ``vdom`` of a check or collect entry, if any."""
    if "vdom" not in spec:
        return None
    if node.profile.name != "fortios":
        return f"vdom is for FortiOS, not {node.profile.name}"
    if not isinstance(spec["vdom"], str) or not spec["vdom"]:
        return "vdom must be a non-empty string"
    return None


def _profile_filenames(node: NodeInfo, vdom: str | None = None) -> set[str]:
    """The filenames of a profile's commands that are known before collecting.

    With *vdom*, also those of the commands collected in that VDOM.
    """
    profile = node.profile
    if vdom is not None:
        return {
            _vdom_filename(vdom, command_to_filename(command))
            for command in profile.vdom_commands
        }
    commands = profile.show_commands + [
        group.discovery_command for group in profile.dynamic_command_groups
    ]
    return {command_to_filename(command) for command in commands}


def collect_node(
    node: NodeInfo, output_dir: Path, extra_commands: Sequence[ExtraCommand] = ()
) -> CollectedData:
    """Collect all show commands from a single node.

    Saves each command output to a file matching the lab-validation naming convention.
    First runs the profile's static ``show_commands``, then expands any
    ``dynamic_command_groups`` (device-driven per-instance state, e.g. SR OS
    VPRNs) into concrete commands and collects those too. *extra_commands*
    run last; one whose filename a profile command has used is an error and
    is not run, as is one for a VDOM that the node does not have. All commands
    share one SSH session, which is reopened when a command fails or returns
    bad output (see _collect_command).
    """
    node_dir = output_dir / node.name
    node_dir.mkdir(parents=True, exist_ok=True)

    result = CollectedData(node=node.name, output_dir=node_dir)

    try:
        session = _Session(node)
    except Exception as e:
        result.errors.append(f"connect: {e}")
        print(f"  {node.name}: FAILED to connect - {e}")
        return result

    try:
        try:
            session.start()
        except RuntimeError as e:
            result.errors.append(str(e))
            print(f"  {node.name}: FAILED {e}")
            return result

        # The VDOMs of a FortiGate in multi-VDOM mode, otherwise None.
        vdoms: list[str] | None = None
        if node.profile.vdom_commands and fortios_multi_vdom(session.conn):
            vdoms = _collect_fortios_vdoms(session, node_dir, result)
        else:
            for command in node.profile.show_commands:
                _collect_command(session, node_dir, command, result)

            for group in node.profile.dynamic_command_groups:
                for command in _expand_dynamic_group(session, group, result):
                    _collect_command(session, node_dir, command, result)

        for extra in extra_commands:
            error = None
            if extra.filename in result.attempted:
                error = f"{extra.filename} is already taken on {node.name}"
            elif extra.vdom is not None and vdoms is None:
                error = f"{node.name} is not in multi-VDOM mode"
            elif extra.vdom is not None and extra.vdom not in (vdoms or []):
                error = f"{node.name} has no VDOM {extra.vdom!r}"
            if error is not None:
                result.errors.append(f"{extra}: {error}")
                print(f"  {node.name}: FAILED {extra} - {error}")
            elif extra.vdom is None:
                _collect_command(session, node_dir, extra.command, result)
            else:
                _collect_in_vdom(session, node_dir, extra.vdom, [extra.command], result)
    finally:
        session.close()

    return result


def _collect_command(
    session: _Session,
    node_dir: Path,
    command: str,
    result: CollectedData,
    filename: str | None = None,
    expect_string: str | None = None,
) -> str | None:
    """Run one command, write its output, and record it. Returns the output.

    The file holds the bytes the device sent. When they are not valid UTF-8,
    a line says so and the file is listed in result.non_utf8_files.

    When send_command raises or the output is bad (see _check_output), the
    command is run again on a new session, up to COMMAND_ATTEMPTS times in
    all. If every attempt fails, the error is recorded, no file is left for
    the command, and None is returned.

    Many text commands print nothing when the feature is not configured, so
    empty output from one is kept once a second session returns it too. A
    "| display json" or configuration command never prints nothing.

    *filename* defaults to the command's conventional filename.
    *expect_string* is the prompt to wait for when it is not the base
    prompt, e.g. inside a FortiOS config context.
    """
    node = session.node
    filename = filename or command_to_filename(command)
    filepath = node_dir / filename
    result.attempted.add(filename)
    may_be_empty = not (
        command.endswith("| display json")
        or command == node.profile.config_command
        or command in node.profile.config_files
    )
    was_empty = False
    error = ""
    for attempt in range(1, COMMAND_ATTEMPTS + 1):
        try:
            if attempt > 1 or not session.ready:
                session.reconnect()
            if expect_string is None:
                output = session.conn.send_command(command, read_timeout=60)
            else:
                # The prompt in a context is long enough that FortiOS wraps
                # commands that netmiko then does not recognize.
                output = send_wrapped_command(session.conn, command, expect_string)
            assert isinstance(output, str)
            data = output.encode("utf-8", "surrogateescape")
            # Rejoins a character that was split across two reads.
            output = data.decode("utf-8", "surrogateescape")
            problem = _check_output(command, output)
            if problem == "empty output" and may_be_empty:
                if was_empty:
                    problem = None
                was_empty = True
            if problem is None:
                filepath.write_bytes(data)
                result.files.append(filename)
                print(f"  {node.name}: collected {filename}")
                if not _is_utf8(data):
                    result.non_utf8_files.append(filename)
                    print(f"  {node.name}: WARNING {filename} is not valid UTF-8")
                return output
            error = problem
        except Exception as e:
            error = str(e)
        print(f"  {node.name}: attempt {attempt} at {filename} failed - {error}")

    # A file from an earlier collection into this directory is out of date.
    filepath.unlink(missing_ok=True)
    result.errors.append(f"{command}: {error}")
    print(f"  {node.name}: FAILED {filename} - {error}")
    return None


def _is_utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _check_output(command: str, output: str) -> str | None:
    """What is wrong with a command's output, or None if nothing is seen."""
    body = _JUNOS_RE_BANNER.sub("", output).strip()
    if not body:
        return "empty output"
    if command.endswith("| display json"):
        # vSRX 21.3 reports a missing routing table in JSON that does not parse.
        if (
            command.startswith("show route table ")
            and '"xnm:error"' in body
            and _JUNOS_NO_TABLE in body
        ):
            return None
        try:
            json.loads(body)
        except json.JSONDecodeError as e:
            return f"output is not JSON: {e}"
    return None


def _fortios_context_prompt(session: _Session) -> str:
    """The prompt inside a context, e.g. 'fgt (root) #'."""
    return rf"{re.escape(session.conn.base_prompt.strip())} \([^)]*\) #"


def _collect_in_vdom(
    session: _Session,
    node_dir: Path,
    vdom: str,
    commands: Sequence[str],
    result: CollectedData,
) -> None:
    """Run commands in a VDOM that the device has."""
    in_context = _fortios_context_prompt(session)
    session.enter_context("config vdom", f"edit {vdom}")
    for command in commands:
        _collect_command(
            session,
            node_dir,
            command,
            result,
            filename=_vdom_filename(vdom, command_to_filename(command)),
            expect_string=in_context,
        )
    session.leave_context()


def _collect_fortios_vdoms(
    session: _Session, node_dir: Path, result: CollectedData
) -> list[str]:
    """Collect a FortiGate in multi-VDOM mode and return its VDOMs.

    Routing commands work only inside a VDOM and interface commands only
    under config global, so those run in their context. Each VDOM's
    output goes to vdom_<name>_<command>.txt. The rest of show_commands,
    such as show, run at the top level as usual.
    """
    node = session.node
    profile = node.profile
    scoped = set(profile.global_commands) | set(profile.vdom_commands)
    for command in profile.show_commands:
        if command not in scoped:
            _collect_command(session, node_dir, command, result)

    in_context = _fortios_context_prompt(session)
    session.enter_context("config global")
    for command in profile.global_commands:
        _collect_command(session, node_dir, command, result, expect_string=in_context)
    vdoms = FORTIOS_VDOM_HEADER.findall(
        session.conn.send_command("get system vdom-property", expect_string=in_context)
    )
    session.leave_context()
    print(f"  {node.name}: VDOMs {vdoms}")

    for vdom in vdoms:
        _collect_in_vdom(session, node_dir, vdom, profile.vdom_commands, result)
    return vdoms


def _expand_dynamic_group(
    session: _Session,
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
    node = session.node
    output = _collect_command(
        session, result.output_dir, group.discovery_command, result
    )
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


def collect_all(
    nodes: list[NodeInfo],
    output_dir: Path,
    extra_commands: Mapping[str, Sequence[ExtraCommand]] | None = None,
) -> list[CollectedData]:
    """Collect show commands from all nodes.

    *extra_commands* are each node's commands beyond its profile's, by name.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Collecting show commands into {output_dir}/")

    results = []
    for node in nodes:
        print(f"Collecting from {node.name} ({node.management_ip})...")
        result = collect_node(
            node, output_dir, (extra_commands or {}).get(node.name, ())
        )
        results.append(result)

    total_files = sum(len(r.files) for r in results)
    total_errors = sum(len(r.errors) for r in results)
    total_non_utf8 = sum(len(r.non_utf8_files) for r in results)
    print(
        f"Collection complete: {total_files} files, {total_errors} errors, "
        f"{total_non_utf8} files not valid UTF-8"
    )

    return results
