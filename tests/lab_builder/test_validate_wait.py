"""Tests for lab_builder validate, with and without --timeout."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pytest

from lab_builder import __main__ as cli, containerlab as clab, validate
from lab_builder.config import CISCO_N9KV
from lab_builder.models import NodeInfo
from lab_builder.validate import CheckResult


class FakeClock:
    """Stands in for the time module; only sleep moves it."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Lab:
    """A lab whose checks take their outcomes from a script per node.

    An outcome is True (pass), False (fail), or an exception to raise. The
    last outcome repeats.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.monkeypatch = monkeypatch
        self.tmp_path = tmp_path
        self.clock = FakeClock()
        self.outcomes: dict[str, list[bool | Exception]] = {}
        self.calls: list[str] = []
        self.unhealthy: set[str] = set()
        # The nodes that were looked at for a console diagnosis.
        self.diagnosed: list[list[str]] = []
        monkeypatch.setattr(
            cli,
            "diagnose_over_console",
            lambda nodes: self.diagnosed.append([n.name for n in nodes]),
        )
        nodes = [
            NodeInfo(
                name=name,
                kind="cisco_n9kv",
                profile=CISCO_N9KV,
                management_ip="1.2.3.4",
            )
            for name in ("n1", "n2")
        ]
        monkeypatch.setattr(clab, "inspect", lambda topology: nodes)
        monkeypatch.setattr(clab, "wait_for_healthy", self._wait_for_healthy)
        monkeypatch.setattr(validate, "time", self.clock)
        monkeypatch.setitem(validate.CHECK_FUNCTIONS, "scripted", self._check)

    def _wait_for_healthy(self, topology: str, node: str, timeout: int) -> None:
        self.calls.append(f"healthy {node}")
        if node in self.unhealthy:
            raise RuntimeError(f"{node}: not healthy after {timeout}s (starting)")

    def _check(self, node: NodeInfo, spec: dict[str, Any]) -> CheckResult:
        self.calls.append(f"check {spec['name']}")
        script = self.outcomes[spec["name"]]
        outcome = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(outcome, Exception):
            raise outcome
        # The detail differs on every call, as device output does.
        detail = f"call {len(self.calls)}"
        return CheckResult("scripted", node.name, outcome, detail)

    def validate(self, timeout: int | None, **outcomes: list[bool | Exception]) -> int:
        """Run validate with one check per keyword. Return the exit code."""
        self.outcomes = outcomes
        checks = self.tmp_path / "checks.yaml"
        checks.write_text(
            "checks:\n"
            + "".join(
                f"  - {{type: scripted, node: n1, name: {n}, description: {n}}}\n"
                for n in outcomes
            )
        )
        args = argparse.Namespace(
            topology="t.clab.yml", checks=str(checks), timeout=timeout
        )
        try:
            cli.cmd_validate(args)
        except SystemExit as e:
            assert isinstance(e.code, int)
            return e.code
        return 0


@pytest.fixture()
def lab(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Lab:
    return Lab(monkeypatch, tmp_path)


def test_without_timeout_runs_once_and_does_not_wait_for_containers(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lab.validate(None, a=[True], b=[False, True]) == 1
    assert lab.calls == ["check a", "check b"]
    out = capsys.readouterr().out.splitlines()
    assert out[1:] == [
        "  [PASS] n1: scripted (a) - call 1",
        "  [FAIL] n1: scripted (b) - call 2",
        "",
        "1 passed, 1 failed",
    ]


def test_without_timeout_does_not_catch_a_check_that_raises(lab: Lab) -> None:
    with pytest.raises(IndexError):
        lab.validate(None, a=[IndexError("list index out of range")])


def test_waits_for_containers_before_the_checks(lab: Lab) -> None:
    assert lab.validate(60, a=[True]) == 0
    assert lab.calls == ["healthy n1", "healthy n2", "check a"]
    assert lab.clock.sleeps == []


def test_an_unhealthy_container_fails_without_running_the_checks(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    lab.unhealthy = {"n2"}
    assert lab.validate(60, a=[True]) == 1
    assert lab.calls == ["healthy n1", "healthy n2"]
    assert "n2: [FAIL] n2: not healthy after" in capsys.readouterr().out


def test_runs_all_checks_until_they_pass_in_the_same_round(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    # a passes, then fails in the round in which b first passes.
    assert lab.validate(600, a=[True, False, True], b=[False, True]) == 0
    assert lab.calls[2:] == ["check a", "check b"] * 3
    assert lab.clock.sleeps == [20, 20]
    out = capsys.readouterr().out.splitlines()
    assert [line.split(" - ")[0] for line in out if line.startswith("  [")] == [
        "  [PASS] n1: scripted (a)",
        "  [FAIL] n1: scripted (b)",
        "  [FAIL] n1: scripted (a)",
        "  [PASS] n1: scripted (b)",
        "  [PASS] n1: scripted (a)",
    ]
    assert out[-1] == "2 passed, 0 failed"


def test_a_failure_with_a_new_detail_is_not_printed_again(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lab.validate(60, a=[False]) == 1
    out = capsys.readouterr().out
    # Once in the first round, and once with the last round's failures.
    assert out.count("[FAIL] n1: scripted (a)") == 2


def test_timeout_reports_the_last_rounds_failures(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    assert lab.validate(50, a=[True], b=[False]) == 1
    # Rounds at 0, 20, 40, and 50 seconds.
    assert lab.clock.sleeps == [20, 20, 10]
    assert lab.calls.count("check b") == 4
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "1 passed, 1 failed",
        "Failing after 50s:",
        "  [FAIL] n1: scripted (b) - call 10",
    ]


def test_zero_timeout_runs_one_round(lab: Lab) -> None:
    assert lab.validate(0, a=[False]) == 1
    assert lab.calls.count("check a") == 1
    assert lab.clock.sleeps == []


def test_a_check_that_raises_fails_that_round_only(
    lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    error = IndexError("list index out of range")
    assert lab.validate(60, a=[error, True], b=[True]) == 0
    assert lab.calls[2:] == ["check a", "check b"] * 2
    out = capsys.readouterr().out
    assert "[FAIL] n1: scripted (a) - IndexError: list index out of range" in out


def test_missing_checks_file_is_a_failure_only_when_waiting(
    lab: Lab, tmp_path: Path
) -> None:
    args = argparse.Namespace(
        topology="t.clab.yml", checks=str(tmp_path / "none.yaml"), timeout=None
    )
    cli.cmd_validate(args)
    args.timeout = 60
    with pytest.raises(SystemExit) as exc:
        cli.cmd_validate(args)
    assert exc.value.code == 1


@pytest.mark.parametrize(
    "timeout,passes,diagnosed",
    [(60, False, [["n1"]]), (60, True, []), (None, False, [])],
)
def test_diagnoses_the_nodes_of_checks_that_failed_after_waiting(
    lab: Lab, timeout: int | None, passes: bool, diagnosed: list[list[str]]
) -> None:
    assert lab.validate(timeout, a=[passes]) == int(not passes)
    assert lab.diagnosed == diagnosed
