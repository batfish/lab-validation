"""Tests for lab_builder.device SSH waiting."""

from __future__ import annotations

import pytest
from netmiko.exceptions import NetmikoTimeoutException

from lab_builder import device, health
from lab_builder.config import CISCO_XRV, FRR
from lab_builder.device import SshConfigError, wait_for_ssh
from lab_builder.models import NodeInfo

# What netmiko 4.8 raises for use_keys=True without a key_file.
KEY_FILE_ERROR = (
    "\nuse_keys has been set to True, but specified key_file does not exist:\n\n"
    "use_keys: True\nkey_file: None\n"
)


@pytest.fixture()
def frr_node() -> NodeInfo:
    return NodeInfo(name="r0", kind="frr", profile=FRR, management_ip="1.2.3.4")


@pytest.fixture()
def bad_connect(monkeypatch) -> list[int]:
    calls: list[int] = []

    def connect(node, timeout=30):
        calls.append(timeout)
        raise ValueError(KEY_FILE_ERROR)

    monkeypatch.setattr(device, "connect", connect)
    monkeypatch.setattr(device.time, "sleep", lambda s: None)
    return calls


def test_connect_passes_key_file_for_key_profiles(monkeypatch, frr_node) -> None:
    kwargs: dict = {}
    monkeypatch.setattr(device, "ConnectHandler", lambda **kw: kwargs.update(kw))
    device.connect(frr_node)
    assert kwargs["use_keys"] is True
    assert kwargs["key_file"] == str(device.SSH_KEY_FILE)


def test_wait_for_ssh_fails_fast_on_config_error(bad_connect, frr_node) -> None:
    with pytest.raises(SshConfigError, match="key_file does not exist"):
        wait_for_ssh(frr_node, timeout=900, interval=15)
    assert len(bad_connect) == 1


def test_convergence_reports_config_error(bad_connect, frr_node) -> None:
    [status] = health.wait_for_convergence([frr_node], timeout=600)
    assert not status.healthy
    assert "key_file does not exist" in status.details
    assert len(bad_connect) == 1


BANNER_ERROR = (
    "\nA paramiko SSHException occurred during connection creation:\n\n"
    "Error reading SSH protocol banner\n\n"
)


def _flaky_connect_handler(monkeypatch, errors: list[Exception]) -> list[float]:
    """Patch ConnectHandler to raise each of *errors* once, then succeed.
    Returns the sleeps between attempts."""
    remaining = list(errors)
    sleeps: list[float] = []

    def connect_handler(**kwargs):
        if remaining:
            raise remaining.pop(0)
        return "conn"

    monkeypatch.setattr(device, "ConnectHandler", connect_handler)
    monkeypatch.setattr(device.time, "sleep", sleeps.append)
    return sleeps


@pytest.fixture()
def xrv_node() -> NodeInfo:
    return NodeInfo(
        name="r1", kind="cisco_xrv", profile=CISCO_XRV, management_ip="1.2.3.4"
    )


def test_connect_retries_banner_error(monkeypatch, xrv_node) -> None:
    # IOS XRv 6.0.1 closes an SSH session opened within about a second of
    # the previous one closing, before sending its banner.
    sleeps = _flaky_connect_handler(
        monkeypatch, [NetmikoTimeoutException(BANNER_ERROR)] * 2
    )
    assert device.connect(xrv_node) == "conn"
    assert sleeps == [2, 2]


def test_connect_gives_up_after_three_banner_errors(monkeypatch, xrv_node) -> None:
    _flaky_connect_handler(monkeypatch, [NetmikoTimeoutException(BANNER_ERROR)] * 3)
    with pytest.raises(NetmikoTimeoutException, match="banner"):
        device.connect(xrv_node)


def test_connect_does_not_retry_other_timeouts(monkeypatch, xrv_node) -> None:
    sleeps = _flaky_connect_handler(
        monkeypatch, [NetmikoTimeoutException("TCP connection to device failed.")]
    )
    with pytest.raises(NetmikoTimeoutException, match="TCP connection"):
        device.connect(xrv_node)
    assert sleeps == []
