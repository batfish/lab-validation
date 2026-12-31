"""Tests for the command_output check."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lab_builder import validate
from lab_builder.config import get_profile
from lab_builder.models import NodeInfo

_SHOW = Path(__file__).parents[2] / "snapshots" / "fortios_ipsec_defaults" / "show"
_COMMAND = "get vpn ipsec tunnel summary"
_TUNNEL_UP = (_SHOW / "fgt1" / "get_vpn_ipsec_tunnel_summary.txt").read_text()
_TUNNEL_DOWN = _TUNNEL_UP.replace("(total,up): 1/1", "(total,up): 1/0")
_SELECTOR_UP = r"'to_peer' .*selectors\(total,up\): 1/1"


def _run(
    monkeypatch, output: str, **spec: Any
) -> tuple[validate.CheckResult, list[str]]:
    commands: list[str] = []

    def run_command(node: NodeInfo, command: str, vdom: str | None = None) -> str:
        commands.append(command)
        return output

    monkeypatch.setattr(validate, "run_command", run_command)
    node = NodeInfo(
        name="fgt1",
        kind="fortinet_fortigate",
        profile=get_profile("fortinet_fortigate"),
        management_ip="192.0.2.1",
    )
    spec = {"type": "command_output", "node": "fgt1", "command": _COMMAND, **spec}
    (result,) = validate.run_checks([node], [spec])
    return result, commands


def test_passes_when_tunnel_is_up(monkeypatch) -> None:
    result, commands = _run(
        monkeypatch, _TUNNEL_UP, matches=[_SELECTOR_UP], excludes=["1/0"]
    )
    assert result.passed, result.detail
    assert commands == [_COMMAND]


def test_fails_with_output_when_tunnel_is_down(monkeypatch) -> None:
    result, _ = _run(monkeypatch, _TUNNEL_DOWN, matches=[_SELECTOR_UP])
    assert not result.passed
    assert repr(_SELECTOR_UP) in result.detail
    assert _TUNNEL_DOWN in result.detail


def test_every_expression_must_match(monkeypatch) -> None:
    result, _ = _run(monkeypatch, _TUNNEL_UP, matches=[_SELECTOR_UP, "to_nobody"])
    assert not result.passed
    assert "not found: 'to_nobody';" in result.detail


def test_fails_on_an_excluded_expression(monkeypatch) -> None:
    result, _ = _run(monkeypatch, _TUNNEL_UP, matches=["to_peer"], excludes=["1/1"])
    assert not result.passed
    assert "excluded but found: '1/1';" in result.detail


def test_anchors_work_on_each_line(monkeypatch) -> None:
    output = "first\nsecond\nthird\n"
    result, _ = _run(monkeypatch, output, matches=["^second$"])
    assert result.passed, result.detail


def test_detail_has_only_the_start_of_the_output(monkeypatch) -> None:
    output = "start\n" + "x\n" * 1000 + "end\n"
    result, _ = _run(monkeypatch, output, matches=["absent"])
    assert "start" in result.detail
    assert "end" not in result.detail


@pytest.mark.parametrize(
    "spec, problem",
    [
        ({"excludes": ["1/0"]}, "matches must be a non-empty list"),
        ({"matches": []}, "matches must be a non-empty list"),
        ({"matches": "to_peer"}, "matches must be a non-empty list"),
        ({"matches": [1]}, "matches must be a non-empty list"),
        ({"matches": [""]}, "matches must be a non-empty list"),
        ({"matches": ["to_peer"], "excludes": "1/0"}, "excludes must be a list"),
        ({"matches": ["to_peer"], "excludes": None}, "excludes must be a list"),
        ({"matches": ["("]}, "invalid expression '('"),
        ({"matches": ["to_peer"], "excludes": ["["]}, "invalid expression '['"),
        ({"matches": ["to_peer"], "exclude": ["1/0"]}, "unknown keys ['exclude']"),
        ({"matches": ["to_peer"], "command": None}, "command must be"),
    ],
)
def test_rejects_bad_spec(monkeypatch, spec, problem) -> None:
    result, commands = _run(monkeypatch, _TUNNEL_UP, **spec)
    assert not result.passed
    assert problem in result.detail
    assert commands == []


def test_reports_a_failed_command(monkeypatch) -> None:
    def fail(node: NodeInfo, command: str, vdom: str | None = None) -> str:
        raise OSError("connection reset")

    node = NodeInfo(
        name="r1", kind="frr", profile=get_profile("frr"), management_ip="192.0.2.1"
    )
    monkeypatch.setattr(validate, "run_command", fail)
    result = validate.check_command_output(node, {"command": "x", "matches": ["y"]})
    assert not result.passed
    assert result.detail == "command failed: connection reset"
