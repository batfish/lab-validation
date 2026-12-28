"""Tests for infra/ec2-teardown.sh, run against a stand-in for the aws CLI."""

import json
import os
import subprocess
from pathlib import Path

import pytest

TEARDOWN = Path(__file__).resolve().parent.parent / "infra" / "ec2-teardown.sh"

# Records each call and answers the queries the teardown makes.
FAKE_AWS = """#!/usr/bin/env bash
echo "$2" >> "${AWS_CALLS}"
case "$2" in
    terminate-instances) echo shutting-down ;;
    describe-instances) [[ -z "${OTHER_INSTANCES}" ]] || echo "${OTHER_INSTANCES}" ;;
    describe-nat-gateways) echo nat-0123456789abcdef0 ;;
esac
"""


def teardown(tmp_path: Path, other_instances: str) -> tuple[str, list[str]]:
    """Run the teardown of a tracked instance. Returns its output and the
    aws subcommands it ran."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "aws").write_text(FAKE_AWS)
    (bin_dir / "aws").chmod(0o755)
    state = tmp_path / ".lab-validation" / "instance.json"
    state.parent.mkdir()
    state.write_text(json.dumps({"instance_id": "i-0aaaaaaaaaaaaaaaa"}))
    calls = tmp_path / "calls"
    calls.touch()
    done = subprocess.run(
        ["bash", str(TEARDOWN)],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "AWS_CALLS": str(calls),
            "OTHER_INSTANCES": other_instances,
        },
    )
    assert not state.exists()
    return done.stdout, calls.read_text().split()


def test_teardown_deletes_nat_gateway_when_no_other_instance(tmp_path: Path) -> None:
    output, calls = teardown(tmp_path, "")
    assert "Deleting NAT gateway: nat-0123456789abcdef0" in output
    assert calls == [
        "terminate-instances",
        "describe-instances",
        "describe-nat-gateways",
        "delete-nat-gateway",
        "wait",
        "describe-addresses",
    ]


@pytest.mark.parametrize(
    ("other_instances", "listed"),
    [
        ("i-0bbbbbbbbbbbbbbbb", "i-0bbbbbbbbbbbbbbbb"),
        (
            "i-0bbbbbbbbbbbbbbbb\ti-0cccccccccccccccc",
            "i-0bbbbbbbbbbbbbbbb, i-0cccccccccccccccc",
        ),
    ],
)
def test_teardown_keeps_nat_gateway_another_instance_uses(
    tmp_path: Path, other_instances: str, listed: str
) -> None:
    output, calls = teardown(tmp_path, other_instances)
    assert f"Keeping the NAT gateway: in use by {listed}." in output
    assert calls == ["terminate-instances", "describe-instances"]
