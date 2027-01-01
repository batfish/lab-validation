"""Tests for the lab_builder health-check command."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from lab_builder import __main__ as cli, containerlab as clab, health
from lab_builder.config import (
    AOSCX,
    CISCO_N9KV,
    CISCO_XRV,
    CRPD,
    VJUNOS_ROUTER,
    VendorProfile,
)
from lab_builder.device import ConsoleError, SshPermanentError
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


class NoSsh:
    """vJunos-routers j1 to j3, a cRPD, and an N9Kv, as health-check finds them.

    *wait* is the node whose SSH the wait gives up on, and *dead* those whose
    SSH does not answer when tried again.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        profiles = {
            "j1": VJUNOS_ROUTER,
            "j2": VJUNOS_ROUTER,
            "j3": VJUNOS_ROUTER,
            "c1": CRPD,
            "n1": CISCO_N9KV,
        }
        nodes = [
            NodeInfo(name=name, kind="k", profile=profile, management_ip="1.2.3.4")
            for name, profile in profiles.items()
        ]
        self.wait = "j2"
        self.dead = {"j2", "j3", "c1", "n1"}
        self.refused: set[str] = set()
        self.unhealthy: set[str] = set()
        self.busy: set[str] = set()
        self.opened: list[str] = []
        monkeypatch.setattr(clab, "inspect", lambda topology: nodes)
        monkeypatch.setattr(clab, "wait_for_healthy", self._wait_for_healthy)
        monkeypatch.setattr(
            health, "wait_for_ssh", lambda node, **kw: node.name != self.wait
        )
        monkeypatch.setattr(health, "check_ssh_reachable", self._reachable)
        monkeypatch.setattr(health, "console", self._console)

    def _wait_for_healthy(self, topology: str, node: str, timeout: int) -> None:
        if node in self.unhealthy:
            raise RuntimeError(f"{node}: not healthy")

    def _reachable(self, node: NodeInfo) -> bool:
        if node.name in self.refused:
            raise SshPermanentError("authentication failed")
        return node.name not in self.dead

    @contextmanager
    def _console(self, node: NodeInfo) -> Iterator:
        self.opened.append(node.name)
        if node.name in self.busy:
            raise ConsoleError("console did not answer or is busy")
        yield lambda command: f"output of {command}"

    def health_check(self) -> int:
        with pytest.raises(SystemExit) as e:
            cli.cmd_health_check(argparse.Namespace(topology="t", timeout=600))
        assert isinstance(e.value.code, int)
        return e.value.code


def test_health_check_asks_the_consoles_of_junos_vms_without_ssh(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lab = NoSsh(monkeypatch)
    assert lab.health_check() == 1
    # j1 answers SSH after all, and c1 and n1 have no console.
    assert lab.opened == ["j2", "j3"]
    out = capsys.readouterr().out
    assert "  j1: [FAIL] SSH timeout\n" in out
    assert (
        "j2: no SSH; asking its serial console why...\n"
        "j2: show system core-dumps\noutput of show system core-dumps\n"
        "j2: configure\noutput of configure\n"
        "j2: commit check\noutput of commit check\n"
    ) in out


def test_health_check_goes_on_from_a_busy_console(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lab = NoSsh(monkeypatch)
    lab.busy = {"j2"}
    lab.refused = {"j3"}
    assert lab.health_check() == 1
    assert lab.opened == ["j2"]
    assert "j2: console did not answer or is busy\n" in capsys.readouterr().out


def test_health_check_opens_no_console_before_containers_are_healthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lab = NoSsh(monkeypatch)
    lab.unhealthy = {"j3"}
    assert lab.health_check() == 1
    assert lab.opened == []


def test_health_check_asks_a_node_whose_ssh_stopped_answering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lab = NoSsh(monkeypatch)
    lab.wait = ""
    lab.dead = {"j3"}
    monkeypatch.setattr(
        cli,
        "wait_for_convergence",
        lambda nodes, timeout: [
            HealthStatus(node="j3", details="SSH not reachable"),
        ],
    )
    assert lab.health_check() == 1
    assert lab.opened == ["j3"]
