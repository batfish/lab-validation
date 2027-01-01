"""CLI entry point for lab_builder: python -m lab_builder <subcommand>."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path

from lab_builder import containerlab as clab
from lab_builder.collector import (
    ExtraCommand,
    collect_all,
    collect_node,
    load_extra_commands,
)
from lab_builder.device import (
    ConfirmationRequired,
    ConsoleError,
    VdomError,
    console,
    push_config as device_push_config,
    run_command,
    wait_for_ssh,
)
from lab_builder.health import diagnose_over_console, wait_for_convergence
from lab_builder.models import HealthStatus, NodeInfo
from lab_builder.snapshot import build_snapshot
from lab_builder.validate import (
    format_result,
    load_checks,
    run_checks,
    wait_for_checks,
)


def cmd_deploy(args: argparse.Namespace) -> None:
    nodes = clab.deploy(args.topology)
    print(f"\nDeployed {len(nodes)} nodes:")
    for n in nodes:
        print(f"  {n.name}: {n.kind} @ {n.management_ip}")
    push_post_boot_configs(args.topology, nodes)


def push_post_boot_configs(topology: str | Path, nodes: list) -> None:
    """Push the configs that a node's startup config cannot apply.

    A FortiGate cannot be switched to multi-VDOM mode from a startup config:
    FortiOS asks to confirm and logs the admin out, and vrnetlab waits on
    the prompt. Such a node has no startup-config in the topology, and its
    config is in configs/<node>.cfg beside it. Once the node is healthy, the
    config is pushed as push-config does, which answers the prompt and logs
    back in.
    """
    for name, config_path in clab.post_boot_configs(topology).items():
        node = next((n for n in nodes if n.name == name), None)
        if node is None:
            continue
        print(f"Waiting for {name} to boot before pushing {config_path.name}...")
        clab.wait_for_healthy(topology, name, node.profile.boot_timeout_seconds)
        if not wait_for_ssh(node, timeout=node.profile.boot_timeout_seconds):
            raise RuntimeError(f"{name}: no SSH, so {config_path} was not pushed")
        config_lines = config_path.read_text().strip().splitlines()
        print(f"Pushing {len(config_lines)} config lines to {name}...")
        device_push_config(node, config_lines)
        print(f"  {name}: {config_path.name} pushed")


def cmd_inspect(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    print(f"{len(nodes)} nodes:")
    for n in nodes:
        print(f"  {n.name}: {n.kind} @ {n.management_ip}")


def wait_for_containers(topology: str | Path, nodes: list) -> list[HealthStatus]:
    """Wait for each node's container to be healthy. Return the failures.

    A vrnetlab node accepts SSH while it is still on its bootstrap config,
    where it has no routing protocol that could fail to converge.
    """
    failures = []
    for node in nodes:
        print(f"Waiting for {node.name}'s container to be healthy...")
        try:
            clab.wait_for_healthy(
                topology, node.name, node.profile.boot_timeout_seconds
            )
        except RuntimeError as e:
            print(f"  {e}")
            failures.append(HealthStatus(node=node.name, details=str(e)))
    return failures


def _print_statuses(statuses: list[HealthStatus]) -> None:
    for s in statuses:
        marker = "OK" if s.healthy else "FAIL"
        print(f"  {s.node}: [{marker}] {s.details}")


def cmd_health_check(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    statuses = wait_for_containers(args.topology, nodes)
    if statuses:
        _print_statuses(statuses)
    else:
        statuses = wait_for_convergence(nodes, timeout=args.timeout)
        _print_statuses(statuses)
        no_ssh = {
            s.node
            for s in statuses
            if s.details in ("SSH timeout", "SSH not reachable")
        }
        diagnose_over_console([n for n in nodes if n.name in no_ssh])
    if not all(s.healthy for s in statuses):
        sys.exit(1)


def _extra_commands(
    topology: str, nodes: list[NodeInfo]
) -> dict[str, list[ExtraCommand]]:
    """load_extra_commands, exiting on a bad entry."""
    try:
        return load_extra_commands(Path(topology), nodes)
    except ValueError as e:
        print(f"Error in checks.yaml:\n{e}")
        sys.exit(1)


def cmd_collect(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    output_dir = Path(args.output_dir)
    extra = _extra_commands(args.topology, nodes)
    results = collect_all(nodes, output_dir, extra)
    if any(r.errors for r in results):
        sys.exit(1)


def _find_node(nodes: list[NodeInfo], name: str) -> NodeInfo:
    """The node called *name*, exiting if there is none."""
    for node in nodes:
        if node.name == name:
            return node
    names = [n.name for n in nodes]
    print(f"Error: node '{name}' not found. Available: {names}")
    sys.exit(1)


def cmd_recollect(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    output_dir = Path(args.output_dir)
    node = _find_node(nodes, args.node)
    extra = _extra_commands(args.topology, nodes).get(args.node, [])
    if collect_node(node, output_dir, extra).errors:
        sys.exit(1)


def cmd_push_config(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    node = _find_node(nodes, args.node)

    config_path = Path(args.config_file)
    config_lines = config_path.read_text().strip().splitlines()
    print(f"Pushing {len(config_lines)} config lines to {args.node}...")
    output = device_push_config(node, config_lines)
    print(output)


def cmd_run(args: argparse.Namespace) -> None:
    node = _find_node(clab.inspect(args.topology), args.node)
    if not args.console:
        _run_commands(args, node, partial(run_command, node, vdom=args.vdom))
        return
    if not node.profile.serial_console:
        print(f"Error: --console is for Junos VMs, and {node.name} is {node.kind}.")
        sys.exit(1)
    if args.vdom is not None:
        print(f"Error: vdom is for FortiOS, not {node.profile.name}")
        sys.exit(1)
    try:
        # vrnetlab uses the console until the container is healthy.
        clab.wait_for_healthy(
            args.topology, node.name, node.profile.boot_timeout_seconds
        )
        with console(node) as run:
            _run_commands(args, node, run)
    except (RuntimeError, ConsoleError) as e:
        print(f"Error: {e}")
        sys.exit(1)


def _run_commands(
    args: argparse.Namespace, node: NodeInfo, run: Callable[..., str]
) -> None:
    """Run and print each command of "run", exiting at one that fails."""
    for command in args.commands:
        print(f"{node.name}: {command}")
        try:
            print(run(command, confirm=args.yes))
        except VdomError as e:
            print(f"Error: {e}")
            sys.exit(1)
        except ConfirmationRequired as e:
            print(e.output)
            print(f"Error: {command!r} asks to confirm, and --yes answers it.")
            sys.exit(1)


def cmd_validate(args: argparse.Namespace) -> None:
    checks_path = Path(args.checks)
    if not checks_path.exists():
        print(f"Warning: checks file not found: {checks_path}")
        # A caller that waits takes success to mean that the lab is ready.
        if args.timeout is not None:
            sys.exit(1)
        return

    nodes = clab.inspect(args.topology)
    checks = load_checks(checks_path)
    if args.timeout is not None:
        unhealthy = wait_for_containers(args.topology, nodes)
        if unhealthy:
            _print_statuses(unhealthy)
            sys.exit(1)
    print(f"Running {len(checks)} validation checks from {checks_path}...")

    if args.timeout is None:
        results = run_checks(nodes, checks)
        for r in results:
            print(format_result(r))
    else:
        results = wait_for_checks(nodes, checks, args.timeout)
    passed = sum(1 for r in results if r.passed)
    failed = sum(1 for r in results if not r.passed)

    print(f"\n{passed} passed, {failed} failed")
    if failed:
        if args.timeout is not None:
            print(f"Failing after {args.timeout}s:")
            for r in results:
                if not r.passed:
                    print(format_result(r))
            failed_nodes = {r.node for r in results if not r.passed}
            diagnose_over_console([n for n in nodes if n.name in failed_nodes])
        sys.exit(1)


def cmd_build_snapshot(args: argparse.Namespace) -> None:
    nodes = clab.inspect(args.topology)
    build_snapshot(
        name=args.name,
        nodes=nodes,
        collected_dir=Path(args.collected_dir),
        snapshots_dir=Path(args.snapshots_dir),
        topology_file=Path(args.topology),
    )


def cmd_destroy(args: argparse.Namespace) -> None:
    clab.destroy(args.topology)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="lab_builder",
        description="Build lab-validation snapshots using containerlab",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # deploy
    p = sub.add_parser("deploy", help="Deploy a containerlab topology")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.set_defaults(func=cmd_deploy)

    # inspect
    p = sub.add_parser("inspect", help="Inspect running topology")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.set_defaults(func=cmd_inspect)

    # health-check
    p = sub.add_parser(
        "health-check", help="Wait for healthy containers and convergence"
    )
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("--timeout", type=int, default=600, help="Timeout in seconds")
    p.set_defaults(func=cmd_health_check)

    # validate
    p = sub.add_parser("validate", help="Run topology-level validation checks")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("--checks", required=True, help="Path to checks.yaml file")
    p.add_argument(
        "--timeout",
        type=int,
        help="Wait for healthy containers, then up to this many seconds for "
        "all checks to pass (default: run the checks once)",
    )
    p.set_defaults(func=cmd_validate)

    # collect
    p = sub.add_parser("collect", help="Collect show commands from all nodes")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("--output-dir", required=True, help="Directory for collected data")
    p.set_defaults(func=cmd_collect)

    # recollect
    p = sub.add_parser("recollect", help="Re-collect show commands from one node")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("node", help="Node name to recollect")
    p.add_argument("--output-dir", required=True, help="Directory for collected data")
    p.set_defaults(func=cmd_recollect)

    # push-config
    p = sub.add_parser("push-config", help="Push config to a node")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("node", help="Node name")
    p.add_argument("config_file", help="File with config lines")
    p.set_defaults(func=cmd_push_config)

    # run
    p = sub.add_parser("run", help="Run show or clear commands on a node")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("node", help="Node name")
    p.add_argument("commands", nargs="+", metavar="command", help="One command, quoted")
    p.add_argument("--yes", action="store_true", help="Confirm a command that asks to")
    p.add_argument("--vdom", help="FortiOS VDOM to run the commands in")
    p.add_argument(
        "--console",
        action="store_true",
        help="Run them on a Junos VM's serial console, for a node without SSH",
    )
    p.set_defaults(func=cmd_run)

    # build-snapshot
    p = sub.add_parser("build-snapshot", help="Package collected data as snapshot")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.add_argument("--name", required=True, help="Snapshot name")
    p.add_argument("--collected-dir", required=True, help="Collected data directory")
    p.add_argument(
        "--snapshots-dir",
        default="snapshots",
        help="Snapshots directory (default: snapshots)",
    )
    p.set_defaults(func=cmd_build_snapshot)

    # destroy
    p = sub.add_parser("destroy", help="Destroy a containerlab topology")
    p.add_argument("topology", help="Path to .clab.yml file")
    p.set_defaults(func=cmd_destroy)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
