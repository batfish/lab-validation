"""Tests for running lab_builder commands inside a FortiOS VDOM."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from lab_builder import __main__ as main_module, collector, device, validate
from lab_builder.collector import ExtraCommand, collect_node, load_extra_commands
from lab_builder.config import FORTIGATE, FRR
from lab_builder.device import VdomError, run_command
from lab_builder.models import NodeInfo

_VDOM_PROPERTY = "== [ root ]\nname: root\n== [ vd2 ]\nname: vd2\n"
_ROUTES = "get router info routing-table all"


def _node(name: str = "fgt", profile=FORTIGATE) -> NodeInfo:
    return NodeInfo(
        name=name,
        kind=profile.containerlab_kind,
        profile=profile,
        management_ip="172.20.20.2",
    )


class _FortiGate:
    """A netmiko connection to a FortiGate that tracks the CLI context."""

    base_prompt = "fgt "

    def __init__(self, multi_vdom: bool = True) -> None:
        self.multi_vdom = multi_vdom
        self.context: list[str] = []
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.disconnected_in: list[str] | None = None

    def _prompt(self) -> str:
        return f"fgt ({self.context[-1]}) #" if self.context else "fgt #"

    def find_prompt(self) -> str:
        return self._prompt()

    def send_command(
        self,
        command: str,
        read_timeout: float = 10,
        expect_string: str | None = None,
        cmd_verify: bool = True,
        strip_command: bool = True,
        strip_prompt: bool = True,
    ) -> str:
        output = self._run(command)
        # As the device sends it: the echo, the output, and the next prompt.
        received = f"{command}\n{output}{self._prompt()}"
        if expect_string is not None:
            assert re.search(expect_string, received), (expect_string, received)
        if not strip_command and not strip_prompt:
            return received
        return output

    def send_command_timing(self, command: str, read_timeout: float = 10) -> str:
        return self._run(command)

    def strip_prompt(self, output: str) -> str:
        return output.rsplit("\n", 1)[0]

    def _run(self, command: str) -> str:
        self.calls.append((command, tuple(self.context)))
        if command in ("config global", "config vdom"):
            self.context = [command.split()[1]]
        elif command.startswith("edit "):
            self.context.append(command.split()[1])
        elif command == "end":
            self.context = []
        elif command == "get system status":
            mode = "multiple" if self.multi_vdom else "disable"
            return f"Virtual domain configuration: {mode}\n"
        elif command == "get system vdom-property":
            return _VDOM_PROPERTY
        else:
            return f"{command} in {'/'.join(self.context) or 'top'}\n"
        return ""

    def disconnect(self) -> None:
        self.disconnected_in = list(self.context)


def _connect_to(monkeypatch, conn: _FortiGate) -> _FortiGate:
    monkeypatch.setattr(device, "connect", lambda node, **kwargs: conn)
    monkeypatch.setattr(collector, "connect", lambda node, **kwargs: conn)
    return conn


def test_run_command_in_vdom(monkeypatch) -> None:
    conn = _connect_to(monkeypatch, _FortiGate())

    assert run_command(_node(), _ROUTES, vdom="vd2") == f"{_ROUTES} in vdom/vd2"
    assert conn.calls[-2:] == [(_ROUTES, ("vdom", "vd2")), ("end", ("vdom", "vd2"))]
    assert conn.disconnected_in == []


@pytest.mark.parametrize(("multi_vdom", "context"), [(True, "global"), (False, "top")])
def test_run_command_under_config_global(monkeypatch, multi_vdom, context) -> None:
    conn = _connect_to(monkeypatch, _FortiGate(multi_vdom))

    output = run_command(_node(), "get system interface", fortios_global=True)

    assert output == f"get system interface in {context}"
    assert conn.disconnected_in == []


@pytest.mark.parametrize(
    ("multi_vdom", "vdom", "problem"),
    [
        (True, "vd3", r"no VDOM 'vd3'; the VDOMs are \['root', 'vd2'\]"),
        (False, "root", "not in multi-VDOM mode"),
    ],
)
def test_run_command_refuses_a_vdom(monkeypatch, multi_vdom, vdom, problem) -> None:
    conn = _connect_to(monkeypatch, _FortiGate(multi_vdom))

    with pytest.raises(VdomError, match=problem):
        run_command(_node(), _ROUTES, vdom=vdom)

    sent = [command for command, _ in conn.calls]
    # "edit" would create the VDOM.
    assert f"edit {vdom}" not in sent
    assert _ROUTES not in sent
    assert conn.disconnected_in == []


def test_run_command_leaves_vdom_after_a_failed_command(monkeypatch) -> None:
    class _Drops(_FortiGate):
        def _run(self, command: str) -> str:
            if command == _ROUTES:
                raise OSError("Socket is closed")
            return super()._run(command)

    conn = _connect_to(monkeypatch, _Drops())

    with pytest.raises(OSError):
        run_command(_node(), _ROUTES, vdom="vd2")
    assert conn.disconnected_in == []


def test_run_command_vdom_on_another_vendor() -> None:
    with pytest.raises(VdomError, match="vdom is for FortiOS, not frr"):
        run_command(_node("r1", FRR), "show ip route", vdom="vd2")


@pytest.mark.parametrize(
    "spec",
    [
        {"type": "route_exists", "table": "default", "prefix": "10.0.0.0/8"},
        {"type": "route_absent", "table": "default", "prefix": "10.0.0.0/8"},
        {"type": "bgp_peer_established", "neighbor": "10.0.13.2"},
        {"type": "bgp_peer_not_established", "neighbor": "10.0.13.2"},
        {"type": "command_output", "command": "get system arp", "matches": ["x"]},
        {
            "type": "policy_lookup",
            "interface": "port3",
            "protocol": "tcp",
            "source": "10.0.13.2",
            "source_port": 40000,
            "destination": "10.255.2.1",
            "destination_port": 443,
            "policy": 1,
        },
    ],
    ids=lambda spec: spec["type"],
)
def test_check_runs_in_its_vdom(monkeypatch, spec) -> None:
    conn = _connect_to(monkeypatch, _FortiGate())

    validate.run_checks([_node()], [{**spec, "node": "fgt", "vdom": "vd2"}])

    (command, context) = conn.calls[-2]
    assert context == ("vdom", "vd2"), command


def test_interface_up_runs_under_config_global(monkeypatch) -> None:
    conn = _connect_to(monkeypatch, _FortiGate())

    validate.run_checks(
        [_node()], [{"type": "interface_up", "node": "fgt", "interface": "port2"}]
    )

    assert ("get system interface physical", ("global",)) in conn.calls


@pytest.mark.parametrize(
    ("spec", "profile", "problem"),
    [
        (
            {"type": "interface_up", "interface": "port2", "vdom": "vd2"},
            FORTIGATE,
            "interface_up takes no vdom",
        ),
        (
            {"type": "route_exists", "table": "default", "vdom": "vd2"},
            FRR,
            "vdom is for FortiOS, not frr",
        ),
        (
            {"type": "command_output", "vdom": None},
            FORTIGATE,
            "vdom must be a non-empty string",
        ),
    ],
)
def test_check_refuses_a_vdom(spec, profile, problem) -> None:
    (result,) = validate.run_checks([_node("n", profile)], [{**spec, "node": "n"}])

    assert (result.passed, result.detail) == (False, problem)


def _write_checks(tmp_path: Path, data: dict) -> Path:
    (tmp_path / "checks.yaml").write_text(yaml.safe_dump(data))
    return tmp_path / "topology.clab.yml"


def test_load_extra_commands_with_vdoms(tmp_path) -> None:
    lookup = {
        "type": "policy_lookup",
        "node": "fgt",
        "interface": "port3",
        "protocol": "tcp",
        "source": "10.0.13.2",
        "source_port": 40000,
        "destination": "10.255.2.1",
        "destination_port": 443,
    }
    command = validate.fortios_policy_lookup_command(lookup)
    topology = _write_checks(
        tmp_path,
        {
            "checks": [{**lookup, "vdom": "root"}, {**lookup, "vdom": "vd2"}],
            "collect": [
                # The check's command, which is collected once.
                {"node": "fgt", "command": command, "vdom": "vd2"},
                {"node": "fgt", "command": "get system arp", "vdom": "vd2"},
                {"node": "fgt", "command": "get system arp"},
            ],
        },
    )

    extra = load_extra_commands(topology, [_node()])["fgt"]

    assert extra == [
        ExtraCommand(command, "root"),
        ExtraCommand(command, "vd2"),
        ExtraCommand("get system arp", "vd2"),
        ExtraCommand("get system arp"),
    ]
    assert extra[2].filename == "vdom_vd2_get_system_arp.txt"


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        (
            {"node": "r1", "command": "show ip route", "vdom": "vd2"},
            "r1: show ip route: vdom is for FortiOS, not frr",
        ),
        (
            {"node": "fgt", "command": _ROUTES, "vdom": "vd2"},
            f"fgt: {_ROUTES}: vdom_vd2_get_router_info_routing-table_all.txt "
            "is already taken",
        ),
        (
            {"node": "fgt", "command": "get system arp", "vdom": ""},
            "fgt: get system arp: vdom must be a non-empty string",
        ),
    ],
)
def test_load_extra_commands_refuses_a_vdom(tmp_path, entry, problem) -> None:
    topology = _write_checks(tmp_path, {"collect": [entry]})

    with pytest.raises(ValueError) as e:
        load_extra_commands(topology, [_node(), _node("r1", FRR)])

    assert str(e.value) == problem


def test_collect_node_runs_extra_commands_in_their_vdom(tmp_path, monkeypatch) -> None:
    conn = _connect_to(monkeypatch, _FortiGate())

    result = collect_node(_node(), tmp_path, [ExtraCommand("get system arp", "vd2")])

    assert result.errors == []
    path = tmp_path / "fgt" / "vdom_vd2_get_system_arp.txt"
    assert path.read_text().startswith("get system arp in vdom/vd2")
    assert conn.disconnected_in == []


@pytest.mark.parametrize(
    ("multi_vdom", "problem"),
    [(True, "fgt has no VDOM 'vd3'"), (False, "fgt is not in multi-VDOM mode")],
)
def test_collect_node_refuses_a_vdom(
    tmp_path, monkeypatch, multi_vdom, problem
) -> None:
    conn = _connect_to(monkeypatch, _FortiGate(multi_vdom))

    result = collect_node(_node(), tmp_path, [ExtraCommand("get system arp", "vd3")])

    assert result.errors == [f"vdom vd3: get system arp: {problem}"]
    assert "edit vd3" not in [command for command, _ in conn.calls]


@pytest.mark.parametrize(
    ("vdom", "code", "printed"),
    [
        ("vd2", None, "get system arp in vdom/vd2"),
        ("vd3", 1, "Error: no VDOM 'vd3'"),
    ],
)
def test_run_with_vdom(monkeypatch, capsys, vdom, code, printed) -> None:
    _connect_to(monkeypatch, _FortiGate())
    monkeypatch.setattr(main_module.clab, "inspect", lambda topology: [_node()])
    argv = ["lab_builder", "run", "t.clab.yml", "fgt", "get system arp"]
    monkeypatch.setattr("sys.argv", [*argv, "--vdom", vdom])

    if code is None:
        main_module.main()
    else:
        with pytest.raises(SystemExit) as e:
            main_module.main()
        assert e.value.code == code

    assert printed in capsys.readouterr().out


def test_collect_node_reads_a_wrapped_command_in_a_vdom(tmp_path, monkeypatch) -> None:
    command = "diagnose firewall iprope lookup 10.0.13.2 40000 10.0.99.2 443 tcp port3"
    answer = (
        "<src [10.0.13.2-40000] dst [10.0.99.2-443] proto tcp dev port3> "
        "matches policy id: 5\n"
    )

    class _Wraps(_FortiGate):
        def send_command(self, sent: str, **kwargs) -> str:
            if sent != command:
                return super().send_command(sent, **kwargs)
            # FortiOS 8.0.3 at 'fgt (vd2) # ': netmiko's echo check fails.
            assert kwargs["cmd_verify"] is False
            received = f"{sent[:-3]} \x08{sent[-3:]}\n{answer}{self._prompt()}"
            assert re.search(kwargs["expect_string"], received)
            return received

    _connect_to(monkeypatch, _Wraps())

    result = collect_node(_node(), tmp_path, [ExtraCommand(command, "vd2")])

    assert result.errors == []
    path = tmp_path / "fgt" / ExtraCommand(command, "vd2").filename
    assert path.read_text() == answer.rstrip("\n")
