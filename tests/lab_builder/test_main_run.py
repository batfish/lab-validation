"""Tests for python -m lab_builder run."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from lab_builder import __main__ as main_module
from lab_builder.config import CISCO_CSR1000V, get_profile
from lab_builder.device import ConfirmationRequired, ConsoleError
from lab_builder.models import NodeInfo


@pytest.fixture()
def calls(monkeypatch) -> list[tuple[str, str, bool]]:
    """One node, r1, whose "clear" commands ask to confirm."""
    calls: list[tuple[str, str, bool]] = []
    node = NodeInfo(
        name="r1", kind="cisco_csr1000v", profile=CISCO_CSR1000V, management_ip="1"
    )

    def run_command(node, command, confirm=False, vdom=None):
        calls.append((node.name, command, confirm))
        if command.startswith("clear") and not confirm:
            raise ConfirmationRequired(command, "Reset? [no]: ")
        return f"output of {command}"

    monkeypatch.setattr(main_module.clab, "inspect", lambda topology: [node])
    monkeypatch.setattr(main_module, "run_command", run_command)
    return calls


def _main(monkeypatch, *args: str) -> None:
    monkeypatch.setattr("sys.argv", ["lab_builder", "run", "t.clab.yml", *args])
    main_module.main()


def test_run_each_command(monkeypatch, capsys, calls) -> None:
    _main(monkeypatch, "r1", "show ip bgp", "clear ip ospf process", "--yes")
    assert calls == [
        ("r1", "show ip bgp", True),
        ("r1", "clear ip ospf process", True),
    ]
    assert capsys.readouterr().out == (
        "r1: show ip bgp\noutput of show ip bgp\n"
        "r1: clear ip ospf process\noutput of clear ip ospf process\n"
    )


def test_run_stops_at_question(monkeypatch, capsys, calls) -> None:
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, "r1", "clear ip ospf process", "show ip bgp")
    assert e.value.code == 1
    assert calls == [("r1", "clear ip ospf process", False)]
    out = capsys.readouterr().out
    assert "Reset? [no]:" in out
    assert "--yes answers it" in out


def test_run_unknown_node(monkeypatch, capsys, calls) -> None:
    with pytest.raises(SystemExit):
        _main(monkeypatch, "r2", "show ip bgp")
    assert "not found. Available: ['r1']" in capsys.readouterr().out
    assert calls == []


class Consoles:
    """One node, r1, of a kind given to run(), and what was done to it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.log: list[str] = []
        self.error: Exception | None = None
        monkeypatch.setattr(
            main_module.clab,
            "wait_for_healthy",
            lambda topology, node, timeout: self.log.append("healthy"),
        )
        monkeypatch.setattr(main_module, "console", self._console)
        monkeypatch.setattr(main_module, "run_command", self._ssh)

    @contextmanager
    def _console(self, node: NodeInfo) -> Iterator:
        if self.error:
            raise self.error
        self.log.append("login")
        yield self._run
        self.log.append("logout")

    def _run(self, command: str, confirm: bool = False) -> str:
        self.log.append(f"console {command}")
        return f"output of {command}"

    def _ssh(self, node: NodeInfo, command: str, **kwargs: object) -> str:
        self.log.append(f"ssh {command}")
        return f"output of {command}"

    def run(self, kind: str, *args: str) -> None:
        node = NodeInfo(
            name="r1", kind=kind, profile=get_profile(kind), management_ip="1"
        )
        self.monkeypatch.setattr(main_module.clab, "inspect", lambda t: [node])
        _main(self.monkeypatch, "r1", *args)


@pytest.fixture()
def consoles(monkeypatch) -> Consoles:
    return Consoles(monkeypatch)


@pytest.mark.parametrize(
    "kind",
    [
        "juniper_vjunosrouter",
        "juniper_vjunosswitch",
        "juniper_vjunosevolved",
        "juniper_vsrx",
    ],
)
def test_run_console_uses_one_session(consoles, capsys, kind) -> None:
    consoles.run(kind, "--console", "configure", "commit check")
    assert consoles.log == [
        "healthy",
        "login",
        "console configure",
        "console commit check",
        "logout",
    ]
    assert capsys.readouterr().out == (
        "r1: configure\noutput of configure\nr1: commit check\noutput of commit check\n"
    )


@pytest.mark.parametrize("kind", ["juniper_crpd", "cisco_csr1000v"])
def test_run_console_refuses_other_kinds(consoles, capsys, kind) -> None:
    with pytest.raises(SystemExit) as e:
        consoles.run(kind, "--console", "show version")
    assert e.value.code == 1
    assert f"--console is for Junos VMs, and r1 is {kind}" in capsys.readouterr().out
    assert consoles.log == []


def test_run_without_console_never_opens_it(consoles) -> None:
    consoles.run("juniper_vjunosrouter", "show version")
    assert consoles.log == ["ssh show version"]


def test_run_console_that_does_not_answer(consoles, capsys) -> None:
    consoles.error = ConsoleError("console did not answer")
    with pytest.raises(SystemExit) as e:
        consoles.run("juniper_vjunosrouter", "--console", "show version")
    assert e.value.code == 1
    assert capsys.readouterr().out == "Error: console did not answer\n"
