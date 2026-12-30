"""Tests for lab_builder.device SSH waiting."""

from __future__ import annotations

import pytest
from netmiko.exceptions import NetmikoTimeoutException, ReadTimeout
from netmiko.fortinet.fortinet_ssh import FortinetSSH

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


class FakeFortiosConn:
    """Records sent lines; replies from a script keyed by line."""

    def __init__(self, replies: dict[str, str], dies_after: str | None = None):
        self.sent: list[str] = []
        self.replies = replies
        self.dies_after = dies_after
        self.alive = True
        self.disconnected = False

    def send_command_timing(self, line: str, read_timeout: int = 30) -> str:
        self.sent.append(line)
        if line == self.dies_after:
            self.alive = False
        return self.replies.get(line, "")

    def is_alive(self) -> bool:
        return self.alive

    def disconnect(self) -> None:
        self.disconnected = True


@pytest.fixture()
def fortios_node() -> NodeInfo:
    from lab_builder.config import FORTIGATE

    return NodeInfo(
        name="fgt",
        kind="fortinet_fortigate",
        profile=FORTIGATE,
        management_ip="1.2.3.4",
    )


FORTIOS_PROMPT = "fgt #"
LOOKUP = (
    "diagnose firewall iprope lookup 172.16.200.55 40000 198.51.100.10 443 tcp port2"
)
LOOKUP_ANSWER = "<src [172.16.200.55]-port2> matches policy id: 1"


class FakeChannel:
    """A terminal that echoes a command and answers it, one chunk per read."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.pending: list[str] = []

    def write_channel(self, data: str) -> None:
        # A bare return is netmiko looking for the prompt.
        self.pending += [f"\n{FORTIOS_PROMPT} "] if data == "\n" else self.replies

    def read_channel(self) -> str:
        return self.pending.pop(0) if self.pending else ""

    # netmiko's clear_buffer reads until this returns nothing.
    read_buffer = read_channel


def _netmiko_conn(monkeypatch, replies: list[str]) -> None:
    """Make run_command use netmiko's own send_command on a FakeChannel."""
    conn = FortinetSSH(host="fgt", auto_connect=False)
    conn.channel = FakeChannel(replies)
    conn.base_prompt = "fgt "
    monkeypatch.setattr(conn, "disconnect", lambda: None)
    monkeypatch.setattr(device, "connect", lambda node: conn)


def _wrapped(command: str, wrap: str) -> str:
    """The echo of *command* on an 80-column terminal, after the prompt."""
    first = 80 - len(f"{FORTIOS_PROMPT} ")
    lines = [command[:first]]
    lines += [command[i : i + 80] for i in range(first, len(command), 80)]
    return wrap.join(lines)


@pytest.mark.parametrize("wrap", ["", " \r", "\r\n", " \x08"])
@pytest.mark.parametrize(
    "command",
    [
        LOOKUP,
        # The wrap falls on a space.
        "diagnose firewall iprope lookup 10.111.111.111 40000 10.2.2.2 443 tcp port2",
        # Two wraps.
        f"{LOOKUP} {LOOKUP}",
        "get system status",
    ],
)
def test_run_command_drops_wrapped_echo(
    monkeypatch, fortios_node, command, wrap
) -> None:
    echo = _wrapped(command, wrap)
    _netmiko_conn(
        monkeypatch,
        [echo[:30], echo[30:] + "\r\n", f"{LOOKUP_ANSWER}\r\n\r\n{FORTIOS_PROMPT} "],
    )
    assert device.run_command(fortios_node, command) == f"{LOOKUP_ANSWER}\n"


def test_run_command_no_output(monkeypatch, fortios_node) -> None:
    _netmiko_conn(monkeypatch, [_wrapped(LOOKUP, " \r"), f"\r\n{FORTIOS_PROMPT} "])
    assert device.run_command(fortios_node, LOOKUP) == ""


def test_run_command_ignores_prompt_before_echo(monkeypatch, fortios_node) -> None:
    _netmiko_conn(
        monkeypatch,
        [
            f"\r\n{FORTIOS_PROMPT} ",
            _wrapped(LOOKUP, " \r"),
            f"\r\n{LOOKUP_ANSWER}\r\n{FORTIOS_PROMPT} ",
        ],
    )
    assert device.run_command(fortios_node, LOOKUP) == LOOKUP_ANSWER


def test_run_command_fails_without_echo(monkeypatch, fortios_node) -> None:
    _netmiko_conn(monkeypatch, [f"{LOOKUP_ANSWER}\r\n{FORTIOS_PROMPT} "])
    with pytest.raises(ReadTimeout):
        device.run_command(fortios_node, LOOKUP, timeout=1)


def test_push_fortios_config_answers_prompt_and_reconnects(
    monkeypatch, fortios_node
) -> None:
    first = FakeFortiosConn(
        {"end": "You will be logged out.\nDo you want to continue? (y/n)"},
        dies_after="y",
    )
    second = FakeFortiosConn({})
    conns = iter([first, second])
    monkeypatch.setattr(device, "connect", lambda node, timeout=30: next(conns))
    monkeypatch.setattr(device, "wait_for_ssh", lambda node, timeout, interval: True)

    device.push_config(
        fortios_node,
        [
            "config system global",
            "    set vdom-mode multi-vdom",
            "end",
            "",
            "# comment",
            "config vdom",
        ],
    )

    assert first.sent == [
        "config system global",
        "set vdom-mode multi-vdom",
        "end",
        "y",
    ]
    assert second.sent == ["config vdom"]
    assert first.disconnected and second.disconnected


def test_push_fortios_config_raises_on_rejected_line(monkeypatch, fortios_node) -> None:
    conn = FakeFortiosConn(
        {"edit vd2": "Could not create VD.\nCommand fail. Return code -4"}
    )
    monkeypatch.setattr(device, "connect", lambda node, timeout=30: conn)

    with pytest.raises(RuntimeError, match="'edit vd2' failed"):
        device.push_config(fortios_node, ["config vdom", "edit vd2", "next"])
    assert conn.sent == ["config vdom", "edit vd2"]
    assert conn.disconnected
