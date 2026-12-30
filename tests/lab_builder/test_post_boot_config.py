"""Tests for the configs lab_builder deploy pushes after boot."""

from __future__ import annotations

from pathlib import Path

import pytest

from lab_builder import __main__ as cli, containerlab as clab
from lab_builder.config import FRR
from lab_builder.models import NodeInfo

TOPOLOGY = """\
name: lab
topology:
  nodes:
    fgt:
      kind: fortinet_fortigate
    fgt-startup:
      kind: fortinet_fortigate
      startup-config: configs/fgt-startup.cfg
    fgt-no-config:
      kind: fortinet_fortigate
    r1:
      kind: linux
"""


@pytest.fixture()
def topology(tmp_path: Path) -> Path:
    (tmp_path / "configs").mkdir()
    for name in ("fgt", "fgt-startup", "r1"):
        (tmp_path / "configs" / f"{name}.cfg").write_text("config system global\n")
    path = tmp_path / "topology.clab.yml"
    path.write_text(TOPOLOGY)
    return path


def test_post_boot_configs(topology: Path) -> None:
    assert clab.post_boot_configs(topology) == {
        "fgt": topology.parent / "configs" / "fgt.cfg"
    }


def test_push_post_boot_configs(
    monkeypatch: pytest.MonkeyPatch, topology: Path
) -> None:
    node = NodeInfo(name="fgt", kind="frr", profile=FRR, management_ip="1.2.3.4")
    pushed: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(clab, "wait_for_healthy", lambda *args: None)
    monkeypatch.setattr(cli, "wait_for_ssh", lambda node, timeout: True)
    monkeypatch.setattr(
        cli,
        "device_push_config",
        lambda node, lines: pushed.append((node.name, lines)),
    )

    cli.push_post_boot_configs(topology, [node])

    assert pushed == [("fgt", ["config system global"])]
