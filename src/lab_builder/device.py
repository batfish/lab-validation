"""SSH device interaction via netmiko."""

from __future__ import annotations

import codecs
import logging
import re
import time
from collections.abc import Buffer, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol

from netmiko import BaseConnection, ConnectHandler
from netmiko.exceptions import NetmikoAuthenticationException, NetmikoTimeoutException
from netmiko.juniper import JuniperTelnet

from lab_builder.models import NodeInfo

# Key for key-only nodes; ec2-setup.sh creates it.
SSH_KEY_FILE = Path.home() / ".ssh" / "id_ed25519"


# IOS XRv 6.0.1 closes an SSH session opened within about a second of the
# previous one closing, before sending its banner.
BANNER_RETRIES = 3
BANNER_RETRY_DELAY = 2


# UTF-8 that keeps a byte that is not valid UTF-8 as a lone surrogate, so
# that encoding the decoded text gives back the bytes the device sent.
KEEP_BYTES = "utf-8-keep-bytes"


def _keep_bytes_encode(text: str, errors: str = "strict") -> tuple[bytes, int]:
    return codecs.utf_8_encode(text, "surrogateescape")


def _keep_bytes_decode(data: Buffer, errors: str = "strict") -> tuple[str, int]:
    # netmiko decodes with errors="ignore", which would drop the byte.
    return codecs.utf_8_decode(data, "surrogateescape", True)


def _find_codec(name: str) -> codecs.CodecInfo | None:
    # Python looks a codec up with hyphens replaced by underscores.
    if name != KEEP_BYTES.replace("-", "_"):
        return None
    return codecs.CodecInfo(_keep_bytes_encode, _keep_bytes_decode, name=KEEP_BYTES)


codecs.register(_find_codec)


def connect(
    node: NodeInfo, timeout: int = 30, encoding: str = "utf-8"
) -> ConnectHandler:
    """Create a netmiko SSH connection to a node."""
    for attempt in range(1, BANNER_RETRIES + 1):
        try:
            return _connect_once(node, timeout, encoding)
        except NetmikoTimeoutException as e:
            if "SSH protocol banner" not in str(e) or attempt == BANNER_RETRIES:
                raise
            time.sleep(BANNER_RETRY_DELAY)
    raise AssertionError("unreachable")


def _connect_once(node: NodeInfo, timeout: int, encoding: str) -> ConnectHandler:
    return ConnectHandler(
        device_type=node.profile.netmiko_device_type,
        host=node.management_ip,
        port=node.ssh_port,
        username=node.username,
        password=node.password,
        # ASA enters privileged mode with the enable password, which the
        # vrnetlab bootstrap sets to the login password.
        secret=node.password,
        use_keys=node.profile.ssh_use_keys,
        key_file=str(SSH_KEY_FILE) if node.profile.ssh_use_keys else None,
        timeout=timeout,
        session_timeout=120,
        encoding=encoding,
        # Containerlab containers get new host keys on each deploy.
        ssh_strict=False,
        system_host_keys=False,
        alt_host_keys=False,
    )


# What a terminal can put into the echo of a command where it wraps it.
WRAP = r"[ \r\n\x08]*"


# The end of a command's output when it asks to confirm, such as
# "[confirm]", "Reset ALL OSPF processes? [no]:", "[yes,no] (no)", or "(y/n)".
QUESTION = re.compile(
    r"(?:\[confirm\]"
    r"|\[(?:yes|no)\]:"
    r"|[\[(](?:yes[/,]no|y/n)[\])][ \t]*\??(?:[ \t]*[\[(](?:y|n|yes|no)[\])])?"
    r")[ \t]*[?:]?[ \t]*\Z",
    re.IGNORECASE,
)


class ConfirmationRequired(Exception):
    """A command asked to confirm and was not to be answered.

    ``output`` is what the command printed, ending with the question.
    """

    def __init__(self, command: str, output: str) -> None:
        super().__init__(f"{command!r} asks to confirm")
        self.output = output


def _confirmation(question: str) -> str:
    """What answers *question*, a match of QUESTION, with yes."""
    lowered = question.lower()
    if "y/n" in lowered:
        return "y"
    if "[confirm]" in lowered:
        return ""  # Return
    return "yes"


FORTIOS_MULTI_VDOM = "Virtual domain configuration: multiple"

# 'get system vdom-property' starts each VDOM with '== [ <name> ]'.
FORTIOS_VDOM_HEADER = re.compile(r"^== \[ (\S+) \]", re.MULTILINE)


class VdomError(Exception):
    """A command cannot be run in the VDOM that was asked for."""


def fortios_multi_vdom(conn: BaseConnection) -> bool:
    """Whether a FortiGate is in multi-VDOM mode."""
    output = conn.send_command("get system status", read_timeout=60)
    assert isinstance(output, str)
    return FORTIOS_MULTI_VDOM in output


def _send_fortios_context(conn: BaseConnection, command: str, context: str) -> None:
    """Send a command and wait for the prompt of *context*."""
    conn.send_command(command, expect_string=rf"\({re.escape(context)}\) #")


def _enter_fortios_vdom(conn: BaseConnection, vdom: str) -> None:
    """Enter a VDOM that exists.

    "edit" creates a VDOM that does not, so the name is looked up first.
    """
    if not fortios_multi_vdom(conn):
        raise VdomError(f"vdom {vdom!r} given, but not in multi-VDOM mode")
    _send_fortios_context(conn, "config global", "global")
    output = conn.send_command(
        "get system vdom-property", expect_string=r"\(global\) #"
    )
    assert isinstance(output, str)
    conn.send_command("end", expect_string=r"#")
    vdoms = FORTIOS_VDOM_HEADER.findall(output)
    if vdom not in vdoms:
        raise VdomError(f"no VDOM {vdom!r}; the VDOMs are {vdoms}")
    _send_fortios_context(conn, "config vdom", "vdom")
    _send_fortios_context(conn, f"edit {vdom}", vdom)


def _echo_pattern(command: str) -> str:
    """The echo of *command*, wherever a terminal has broken it."""
    return WRAP.join(re.escape(c) for c in "".join(command.split()))


def send_wrapped_command(
    conn: BaseConnection, command: str, prompt: str, timeout: int = 60
) -> str:
    """send_command for a command whose echo the terminal may break.

    *prompt* matches the prompt that follows the command. Returns the output
    without the echo and the prompt.
    """
    echo = _echo_pattern(command)
    output = conn.send_command(
        command,
        expect_string=rf"{echo}[^\n]*\n[\s\S]*?{prompt}",
        read_timeout=timeout,
        cmd_verify=False,
        strip_command=False,
        strip_prompt=False,
    )
    assert isinstance(output, str)
    echo_line = re.search(rf"{echo}[^\n]*\n?", output)
    assert echo_line is not None
    stripped: str = conn.strip_prompt(output[echo_line.end() :])
    return stripped


def _send_for_output(
    conn: BaseConnection,
    command: str,
    prompt: str,
    timeout: int,
    confirm: bool,
) -> str:
    """Send a command in an open session and return its output.

    *prompt* matches the prompt that follows the command. A command that asks
    to confirm is answered only if *confirm* is set. Otherwise
    ConfirmationRequired is raised with the question still open.
    """
    echo = _echo_pattern(command)
    end = rf"(?:{prompt}|(?i:{QUESTION.pattern}))"
    output = conn.send_command(
        command,
        # A prompt ends the output only after the echo, so that one left
        # from before the command does not.
        expect_string=rf"{echo}[^\n]*\n[\s\S]*?{end}",
        read_timeout=timeout,
        cmd_verify=False,
        strip_command=False,
        strip_prompt=False,
    )
    assert isinstance(output, str)
    # The expect_string matched, so the echo is there.
    echo_line = re.search(rf"{echo}[^\n]*\n?", output)
    assert echo_line is not None
    output = output[echo_line.end() :]
    while question := QUESTION.search(output):
        if not confirm:
            raise ConfirmationRequired(command, output.replace("\x08", ""))
        answered = conn.send_command(
            _confirmation(question.group()),
            expect_string=rf"\n[\s\S]*?{end}",
            read_timeout=timeout,
            cmd_verify=False,
            strip_command=False,
            strip_prompt=False,
        )
        assert isinstance(answered, str)
        output += answered
    stripped: str = conn.strip_prompt(output)
    return stripped.replace("\x08", "")


def run_command(
    node: NodeInfo,
    command: str,
    timeout: int = 60,
    confirm: bool = False,
    vdom: str | None = None,
    fortios_global: bool = False,
) -> str:
    """Run a single command on a node and return the output.

    A command that asks to confirm is answered only if *confirm* is set.
    Otherwise the session is closed and ConfirmationRequired raised.

    *vdom* runs the command in that VDOM of a FortiGate in multi-VDOM mode,
    and raises VdomError for another vendor, a FortiGate not in that mode, or
    a VDOM that it does not have. *fortios_global* is for a command that a
    FortiGate in multi-VDOM mode takes only under "config global"; without
    that mode it changes nothing.

    netmiko recognizes a command's echo only when it is unbroken, and a
    terminal breaks a long one: FortiOS wraps at 80 columns.
    """
    if vdom is not None and node.profile.name != "fortios":
        raise VdomError(f"vdom is for FortiOS, not {node.profile.name}")
    conn = connect(node)
    hung_up = False
    in_context = False
    try:
        if vdom is not None:
            # Set first, so that a failure part way in is left too.
            in_context = True
            _enter_fortios_vdom(conn, vdom)
        elif fortios_global and fortios_multi_vdom(conn):
            in_context = True
            _send_fortios_context(conn, "config global", "global")
        prompt = re.escape(conn.find_prompt())
        try:
            return _send_for_output(conn, command, prompt, timeout, confirm)
        except ConfirmationRequired:
            # Close without disconnect(), whose Return and "exit" answer
            # a "[confirm]".
            conn.paramiko_cleanup()
            hung_up = True
            raise
    finally:
        if not hung_up:
            try:
                # netmiko's FortiOS cleanup may send "config global", which
                # fails inside a context.
                if in_context:
                    conn.send_command_timing("end")
            finally:
                conn.disconnect()


# The port of a vrnetlab container that serves its VM's serial console.
CONSOLE_PORT = 5000

# Seconds to wait for the console to accept the connection.
CONSOLE_CONNECT_TIMEOUT = 10

# Seconds to wait for a command on the console. "commit check" takes minutes
# on a node whose rpd keeps crashing.
CONSOLE_COMMAND_TIMEOUT = 300


class ConsoleError(Exception):
    """A serial console did not answer, or stopped answering."""


class ConsoleCommand(Protocol):
    def __call__(self, command: str, confirm: bool = False) -> str: ...


def _console_error(node: NodeInfo, what: str, e: Exception) -> ConsoleError:
    return ConsoleError(
        f"console at {node.management_ip} port {CONSOLE_PORT} {what} "
        f"({type(e).__name__})"
    )


class _JunosConsole(JuniperTelnet):
    def telnet_login(self, *args: Any, **kwargs: Any) -> str:
        # netmiko takes only ">" and "#" to end a prompt, and an earlier
        # session may have been left in the shell, whose prompt ends in "%",
        # or "$" on Junos Evolved.
        kwargs["alt_prompt_terminator"] = r"[>%$]\s*$"
        output: str = super().telnet_login(*args, **kwargs)
        return output

    def enter_cli_mode(self) -> None:
        # netmiko leaves only a root shell. "exit" goes back from the shell
        # that "start shell" opened.
        if self._determine_mode() == "shell":
            self.write_channel("exit" + self.RETURN)
            self.read_until_pattern(pattern=r"> ", read_timeout=10)


def _log_in_on_console(node: NodeInfo) -> BaseConnection:
    def log_in() -> BaseConnection:
        return _JunosConsole(
            device_type=f"{node.profile.netmiko_device_type}_telnet",
            host=node.management_ip,
            port=CONSOLE_PORT,
            username=node.username,
            password=node.password,
            conn_timeout=CONSOLE_CONNECT_TIMEOUT,
            # netmiko ends a telnet line with "\r\n", which a serial console
            # takes as two Returns: the second gives another prompt, and
            # answers a question with its default.
            default_enter="\r",
        )

    try:
        return log_in()
    except Exception:
        # A session left in configuration mode fails netmiko's setup, which
        # logs it out as it gives up.
        return log_in()


@contextmanager
def console(node: NodeInfo) -> Iterator[ConsoleCommand]:
    """Log in on a node's serial console and yield what runs a command there.

    The commands share one session, so that "configure" applies to those
    after it. The session is logged out at the end. vrnetlab uses the console
    while a node boots, so call this only once its container is healthy. A
    console may serve one client at a time: one that is in use does not
    answer. Raises ConsoleError for that, and for a command that gets no
    prompt back in time, and ConfirmationRequired as run_command does.
    """
    try:
        conn = _log_in_on_console(node)
    except Exception as e:
        raise _console_error(node, "did not answer or is busy", e) from e

    def run(command: str, confirm: bool = False) -> str:
        # The prompt ends in ">", or "#" in configuration mode.
        prompt = rf"{re.escape(conn.base_prompt)}[>#]"
        try:
            return _send_for_output(
                conn, command, prompt, CONSOLE_COMMAND_TIMEOUT, confirm
            )
        except Exception as e:
            # Ctrl-C drops an open question or a command still running, which
            # the Return of logging out would otherwise answer.
            conn.write_channel("\x03")
            if isinstance(e, ConfirmationRequired):
                raise
            raise _console_error(node, "stopped answering", e) from e

    try:
        yield run
    finally:
        conn.disconnect()


# Seconds to wait for a FortiGate to accept logins again after a command
# that ends the session, such as set vdom-mode multi-vdom.
FORTIOS_RELOGIN_TIMEOUT = 300


# Vendors whose configuration changes wait for a commit.
COMMIT_VENDORS = frozenset({"junos", "iosxr", "sros"})


def push_config(node: NodeInfo, config_lines: list[str]) -> str:
    """Push configuration lines to a node.

    On Junos (set format), IOS XR, and SR OS the lines are committed, and
    the answer to the commit is returned. On FortiOS they are CLI config,
    applied as they are sent. Elsewhere they are entered in configuration
    mode, a shell run as root on FRR and SONiC, and the whole session is
    returned, with the device's answer to each line.
    """
    if node.profile.name == "fortios":
        return _push_fortios_config(node, config_lines)
    lines = [line.strip() for line in config_lines]
    lines = [line for line in lines if line and not line.startswith("#")]
    conn = connect(node)
    try:
        output: str
        if node.profile.name in COMMIT_VENDORS:
            conn.config_mode()
            for line in lines:
                conn.send_command_timing(line)
            output = conn.send_command_timing("commit")
            conn.exit_config_mode()
        else:
            # A line such as NX-OS "feature bgp" takes a while.
            output = conn.send_config_set(lines, read_timeout=60)
        return output
    finally:
        conn.disconnect()


class SshPermanentError(Exception):
    """SSH error that will not resolve by retrying (e.g., auth failure)."""


class SshConfigError(SshPermanentError):
    """netmiko rejected the connection arguments before connecting."""


def check_ssh_reachable(node: NodeInfo, timeout: int = 10) -> bool:
    """Check if SSH is reachable on a node.

    Raises SshPermanentError for errors that won't resolve by retrying.
    """
    try:
        conn = connect(node, timeout=timeout)
        conn.disconnect()
        return True
    except NetmikoAuthenticationException as e:
        raise SshPermanentError(f"authentication failed: {e}") from e
    except ValueError as e:
        # e.g. use_keys with a missing key_file. netmiko raises this before
        # opening a socket, so retrying cannot help.
        raise SshConfigError(str(e).strip()) from e
    except Exception:
        return False


@contextmanager
def quiet_paramiko() -> Iterator[None]:
    """Keep paramiko from printing a traceback for each failed SSH attempt."""
    logger = logging.getLogger("paramiko.transport")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        yield
    finally:
        logger.setLevel(level)


def wait_for_ssh(
    node: NodeInfo,
    timeout: int = 900,
    interval: int = 15,
    max_auth_failures: int = 5,
) -> bool:
    """Wait until SSH is reachable on a node.

    Returns True if reachable within timeout, False otherwise.
    Raises SshPermanentError if authentication fails repeatedly (more than
    *max_auth_failures* consecutive times), indicating bad credentials
    rather than a device still booting. Raises SshConfigError at once.
    """
    deadline = time.time() + timeout
    attempt = 0
    consecutive_auth_failures = 0
    with quiet_paramiko():
        while time.time() < deadline:
            attempt += 1
            try:
                if check_ssh_reachable(node, timeout=10):
                    print(f"  {node.name}: SSH reachable (attempt {attempt})")
                    return True
                consecutive_auth_failures = 0
            except SshConfigError:
                raise
            except SshPermanentError:
                consecutive_auth_failures += 1
                remaining = int(deadline - time.time())
                print(
                    f"  {node.name}: SSH auth failed "
                    f"(attempt {attempt}, "
                    f"{consecutive_auth_failures}/{max_auth_failures}, "
                    f"{remaining}s remaining)"
                )
                if consecutive_auth_failures >= max_auth_failures:
                    raise
                time.sleep(interval)
                continue
            remaining = int(deadline - time.time())
            print(
                f"  {node.name}: SSH not ready "
                f"(attempt {attempt}, {remaining}s remaining)"
            )
            time.sleep(interval)
        return False


def _push_fortios_config(node: NodeInfo, config_lines: list[str]) -> str:
    """Send FortiOS config lines one at a time.

    A line that asks "(y/n)" is answered y. Switching to multi-VDOM mode
    asks, then logs the admin out; the rest of the lines are sent over a
    new session. vrnetlab's startup config cannot do this. Raises
    RuntimeError if FortiOS rejects a line.
    """
    outputs: list[str] = []
    conn = connect(node)
    try:
        for line in config_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            output: str = conn.send_command_timing(stripped, read_timeout=30)
            outputs.append(f"{stripped}\n{output}")
            if "Command fail" in output:
                raise RuntimeError(f"{node.name}: {stripped!r} failed: {output}")
            if "(y/n)" not in output:
                continue
            try:
                outputs.append(conn.send_command_timing("y", read_timeout=30))
            except (OSError, EOFError):
                pass
            if conn.is_alive():
                continue
            conn.disconnect()
            if not wait_for_ssh(node, timeout=FORTIOS_RELOGIN_TIMEOUT, interval=10):
                raise RuntimeError(f"{node.name}: no SSH after {stripped!r}")
            conn = connect(node)
    finally:
        conn.disconnect()
    return "\n".join(outputs)
