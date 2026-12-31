"""Tests for python -m lab_builder run."""

from __future__ import annotations

import pytest

from lab_builder import __main__ as main_module
from lab_builder.config import CISCO_CSR1000V
from lab_builder.device import ConfirmationRequired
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
