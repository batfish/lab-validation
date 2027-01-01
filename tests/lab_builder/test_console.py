"""Tests for lab_builder's serial console, against a fake one over telnet."""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator

import pytest

from lab_builder import device
from lab_builder.config import VJUNOS_ROUTER
from lab_builder.device import ConfirmationRequired, ConsoleError
from lab_builder.models import NodeInfo

QUESTION = "Reboot the system ? [yes,no] (no) "


class FakeConsole:
    """A Junos VM's serial console, serving one client at a time.

    As on a real one, a carriage return and a line feed are each a Return, and
    the session stays as a client left it.

    *state* is what the session is at: "login", "cli", "configure", or "shell".
    *shell* is the shell's prompt.
    """

    def __init__(self) -> None:
        self.state = "login"
        self.shell = "% "
        self.received = b""
        self.lines: list[str] = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            with client:
                try:
                    self._converse(client)
                except OSError:
                    pass  # The client hung up with an answer on its way.

    def _converse(self, client: socket.socket) -> None:
        line = ""
        while data := client.recv(1024):
            self.received += data
            for char in data.decode():
                if char == "\x03":
                    line = ""
                    if self.state == "question":
                        self.state = "cli"
                elif char in "\r\n":
                    client.sendall(f"{line}\r\n{self._answer(line)}".encode())
                    line = ""
                else:
                    line += char

    def _prompt(self) -> str:
        return {
            "login": "\r\nlogin: ",
            "username": "Password:",
            "cli": "admin@r1> ",
            "configure": "[edit]\r\nadmin@r1# ",
            "shell": self.shell,
            "question": QUESTION,
            "busy": "",
        }[self.state]

    def _answer(self, line: str) -> str:
        out = ""
        if self.state == "login":
            if line:
                self.state = "username"
        elif self.state == "username":
            self.state = "cli"
        elif line:
            self.lines.append(line)
            if self.state == "question":
                self.state = "cli"
            elif self.state == "shell":
                self.state = "cli" if line == "exit" else "shell"
            elif line == "exit":
                self.state = "login"
            elif line == "exit configuration-mode":
                self.state = "cli"
            elif line == "configure":
                self.state = "configure"
            elif line == "request system reboot":
                self.state = "question"
            elif line == "monitor":
                self.state = "busy"
            elif line.startswith("set cli screen-width"):
                out = self._cli_only("Screen width set to 511\r\n")
            elif line.startswith("set cli complete"):
                out = self._cli_only("Disabling complete-on-space\r\n")
            elif line.startswith("set cli screen-length"):
                out = self._cli_only("Screen length set to 0\r\n")
            else:
                out = f"output of {line}\r\n\r\n"
        return out + self._prompt()

    def _cli_only(self, answer: str) -> str:
        return answer if self.state == "cli" else "syntax error.\r\n"


@pytest.fixture()
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeConsole]:
    console = FakeConsole()
    monkeypatch.setattr(device, "CONSOLE_PORT", console.port)
    yield console
    console.server.close()


NODE = NodeInfo(
    name="r1",
    kind="juniper_vjunosrouter",
    profile=VJUNOS_ROUTER,
    management_ip="127.0.0.1",
)


def test_commands_share_a_session_that_is_logged_out(fake: FakeConsole) -> None:
    with device.console(NODE) as run:
        assert run("show version") == "output of show version\n"
        run("configure")
        assert run("commit check").startswith("output of commit check\n")
    assert fake.lines[-4:] == [
        "configure",
        "commit check",
        "exit configuration-mode",
        "exit",
    ]
    assert fake.state == "login"


@pytest.mark.parametrize(
    "state,shell",
    [
        ("cli", ""),
        ("configure", ""),
        ("shell", "% "),
        # Junos Evolved.
        ("shell", "[vrf:none] admin@r1:~$ "),
    ],
)
def test_logs_in_where_a_session_was_left(
    fake: FakeConsole, state: str, shell: str
) -> None:
    fake.state, fake.shell = state, shell
    with device.console(NODE) as run:
        assert run("show version") == "output of show version\n"


def test_sends_one_return_per_command(fake: FakeConsole) -> None:
    with device.console(NODE) as run:
        run("show version")
    assert b"show version\r" in fake.received
    assert b"show version\r\n" not in fake.received


def test_drops_a_question_that_is_not_to_be_answered(fake: FakeConsole) -> None:
    with pytest.raises(ConfirmationRequired) as e:
        with device.console(NODE) as run:
            run("request system reboot")
    assert e.value.output == QUESTION
    # Nothing answered it: the next line typed was the logout.
    assert fake.lines[-2:] == ["request system reboot", "exit"]
    assert b"request system reboot\r\x03" in fake.received


def test_a_command_that_gets_no_prompt_back(
    fake: FakeConsole, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(device, "CONSOLE_COMMAND_TIMEOUT", 1)
    with pytest.raises(ConsoleError, match="stopped answering"):
        with device.console(NODE) as run:
            run("monitor")
    assert b"monitor\r\x03" in fake.received


def test_a_console_in_use_does_not_answer(fake: FakeConsole) -> None:
    with socket.create_connection(("127.0.0.1", fake.port)):
        with pytest.raises(ConsoleError, match="did not answer or is busy"):
            with device.console(NODE):
                pass
