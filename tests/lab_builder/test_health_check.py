"""Tests for the lab_builder health-check command."""

from __future__ import annotations

import argparse

import pytest

from lab_builder import __main__ as cli, containerlab as clab, health
from lab_builder.config import (
    AOSCX,
    CISCO_N9KV,
    CISCO_XRV,
    VJUNOS_ROUTER,
    VendorProfile,
)
from lab_builder.models import HealthStatus, NodeInfo


@pytest.fixture()
def nodes() -> list[NodeInfo]:
    return [
        NodeInfo(
            name=name, kind="cisco_n9kv", profile=CISCO_N9KV, management_ip="1.2.3.4"
        )
        for name in ("n1", "n2")
    ]


def run_health_check(
    monkeypatch: pytest.MonkeyPatch,
    nodes: list[NodeInfo],
    unhealthy: set[str],
) -> list[tuple]:
    """Run health-check, returning the waits and polls in the order made."""
    calls: list[tuple] = []

    def wait_for_healthy(topology: str, node: str, timeout: int) -> None:
        calls.append(("healthy", topology, node, timeout))
        if node in unhealthy:
            raise RuntimeError(f"{node}: not healthy after {timeout}s (starting)")

    def wait_for_convergence(
        polled: list[NodeInfo], timeout: int
    ) -> list[HealthStatus]:
        calls.append(("converge", [n.name for n in polled]))
        return [HealthStatus(node=n.name, ssh_reachable=True) for n in polled]

    monkeypatch.setattr(clab, "inspect", lambda topology: nodes)
    monkeypatch.setattr(clab, "wait_for_healthy", wait_for_healthy)
    monkeypatch.setattr(cli, "wait_for_convergence", wait_for_convergence)
    cli.cmd_health_check(argparse.Namespace(topology="t.clab.yml", timeout=600))
    return calls


def test_health_check_waits_for_containers_before_polling(
    monkeypatch: pytest.MonkeyPatch, nodes: list[NodeInfo]
) -> None:
    timeout = CISCO_N9KV.boot_timeout_seconds
    assert run_health_check(monkeypatch, nodes, unhealthy=set()) == [
        ("healthy", "t.clab.yml", "n1", timeout),
        ("healthy", "t.clab.yml", "n2", timeout),
        ("converge", ["n1", "n2"]),
    ]


def test_health_check_fails_a_node_that_does_not_turn_healthy(
    monkeypatch: pytest.MonkeyPatch,
    nodes: list[NodeInfo],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        run_health_check(monkeypatch, nodes, unhealthy={"n2"})
    assert exc.value.code == 1
    assert "n2: [FAIL] n2: not healthy after" in capsys.readouterr().out


@pytest.mark.parametrize(
    "profile,expected",
    [
        (CISCO_N9KV, "no sessions found (looked for BGP, OSPF, IS-IS)"),
        (VJUNOS_ROUTER, "no sessions found (looked for BGP, OSPF, IS-IS)"),
        (CISCO_XRV, "no sessions found (looked for BGP)"),
        (AOSCX, "no routing protocols polled on aoscx"),
    ],
)
def test_node_with_no_sessions_says_what_was_looked_for(
    monkeypatch: pytest.MonkeyPatch, profile: VendorProfile, expected: str
) -> None:
    # No command output that any vendor's check reads a session in.
    monkeypatch.setattr(health, "wait_for_ssh", lambda node, **kwargs: True)
    monkeypatch.setattr(health, "run_command", lambda node, command, **kwargs: "{}")
    node = NodeInfo(name="n1", kind="k", profile=profile, management_ip="1.2.3.4")
    status = health.check_node_health(node)
    assert status.details == expected
    assert status.healthy
