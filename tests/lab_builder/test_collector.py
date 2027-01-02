"""Tests for lab_builder.collector, focused on dynamic command expansion."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from netmiko.channel import SSHChannel

import lab_builder.__main__ as cli
import lab_builder.collector as collector
import lab_builder.device as device
from lab_builder.collector import (
    ExtraCommand,
    collect_all,
    collect_node,
    load_extra_commands,
)
from lab_builder.config import (
    CISCO_ASAV,
    CISCO_XRV,
    FORTIGATE,
    NOKIA_SRSIM,
    VJUNOS_ROUTER,
    VendorProfile,
    command_to_filename,
)
from lab_builder.models import NodeInfo

# A discovery command output naming two VPRNs (the live SR-SIM 26.3.R1 shape).
_VPRN_DISCOVERY_JSON = """{
    "nokia-state:vprn": [
        {"service-name": "RED", "oper-service-id": 100},
        {"service-name": "BLUE", "oper-service-id": 200}
    ]
}"""


# vSRX 21.3R1.9's answer for a routing table that does not exist: the message is
# not followed by a comma, and the object and its array are not closed.
_VSRX_NO_TABLE = """{
    "xnm:error" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/xnm/1.1/xnm",
                        "xmlns:xnm" : "http://xml.juniper.net/xnm/1.1/xnm"
                       },
        "source-daemon" : [
        {
            "data" : "routing"
        }
        ],
        "message" : [
        {
            "data" : "No routing tables matching specification."
        }
        ]
        "cli" : [
        {
            "banner" : [
            {
            }
            ]
        }
        ]
}
"""


def _sros_node() -> NodeInfo:
    return NodeInfo(
        name="r1",
        kind="nokia_srsim",
        profile=NOKIA_SRSIM,
        management_ip="172.20.20.2",
    )


class _FakeConnection:
    """A netmiko connection stub that answers send_command from a function."""

    def __init__(self, answer) -> None:
        self._answer = answer
        self.disconnected = False

    def send_command(self, command: str, read_timeout: int = 60) -> str:
        return self._answer(command)

    def disconnect(self) -> None:
        self.disconnected = True


def _fake_connect(monkeypatch, answer) -> list[_FakeConnection]:
    """Patch collector.connect to hand out _FakeConnections answering with
    ``answer``. Returns the list of connections opened."""
    opened: list[_FakeConnection] = []

    def _connect(node: NodeInfo, **kwargs) -> _FakeConnection:
        conn = _FakeConnection(answer)
        opened.append(conn)
        return conn

    monkeypatch.setattr(collector, "connect", _connect)
    return opened


def _canned(monkeypatch, responses: dict[str, str]) -> list[_FakeConnection]:
    """Answer with canned text keyed by command.

    Unlisted commands return "{}" (the SR OS empty-state shape), so a test only
    needs to spell out the commands it cares about.
    """
    return _fake_connect(monkeypatch, lambda command: responses.get(command, "{}"))


def test_collect_node_discovers_and_expands_vprns(tmp_path, monkeypatch) -> None:
    # The SR OS profile enumerates VPRNs from the device, then collects each
    # VPRN's route-table and interface state under the per-VPRN filename the
    # SrosValidator discovers by glob.
    responses = {
        "info json /state service vprn * oper-service-id": _VPRN_DISCOVERY_JSON,
        'info json /state service vprn "RED" route-table': '{"red-rt": true}',
        'info json /state service vprn "RED" interface *': '{"red-if": true}',
        'info json /state service vprn "RED" bgp neighbor *': '{"red-bgp": true}',
        'info json /state service vprn "BLUE" route-table': '{"blue-rt": true}',
        'info json /state service vprn "BLUE" interface *': '{"blue-if": true}',
        'info json /state service vprn "BLUE" bgp neighbor *': '{"blue-bgp": true}',
    }
    _canned(monkeypatch, responses)

    result = collect_node(_sros_node(), tmp_path)

    node_dir = tmp_path / "r1"
    # Discovery output is saved as part of the snapshot.
    assert (node_dir / "info_json_state_service_vprn_oper-service-id.txt").is_file()
    # Per-VPRN files exist for both discovered names, with the expected content.
    for name, tag in [("RED", "red"), ("BLUE", "blue")]:
        rt = node_dir / f"info_json_state_service_vprn_{name}_route-table.txt"
        intf = node_dir / f"info_json_state_service_vprn_{name}_interface.txt"
        assert rt.read_text() == f'{{"{tag}-rt": true}}'
        assert intf.read_text() == f'{{"{tag}-if": true}}'
        bgp = node_dir / f"info_json_state_service_vprn_{name}_bgp_neighbor.txt"
        assert bgp.read_text() == f'{{"{tag}-bgp": true}}'
        assert bgp.name in result.files
        assert rt.name in result.files
        assert intf.name in result.files
    assert not result.errors


def test_collect_node_no_vprns_collects_no_vprn_files(tmp_path, monkeypatch) -> None:
    # A device with no VPRN yields an empty discovery list and therefore no
    # per-VPRN files -- an improvement over the old hardcoded "red" probe, which
    # wrote an empty {} file on every node regardless.
    responses = {
        "info json /state service vprn * oper-service-id": '{"nokia-state:vprn": []}',
    }
    _canned(monkeypatch, responses)

    result = collect_node(_sros_node(), tmp_path)

    node_dir = tmp_path / "r1"
    vprn_files = list(node_dir.glob("info_json_state_service_vprn_*_route-table.txt"))
    assert vprn_files == []
    # The discovery command itself still ran and was saved.
    assert (node_dir / "info_json_state_service_vprn_oper-service-id.txt").is_file()
    assert not result.errors


def test_collect_node_discovery_failure_is_recorded_not_fatal(
    tmp_path, monkeypatch
) -> None:
    # If the discovery command errors, the group expands to nothing and the
    # error is recorded; static commands are unaffected.
    def _answer(command: str) -> str:
        if "service vprn" in command:
            raise RuntimeError("boom")
        return "{}"

    _fake_connect(monkeypatch, _answer)

    result = collect_node(_sros_node(), tmp_path)

    node_dir = tmp_path / "r1"
    assert list(node_dir.glob("info_json_state_service_vprn_*")) == []
    assert any("oper-service-id" in e for e in result.errors)
    # A static command still produced a file.
    assert (node_dir / "info_json_state_system.txt").is_file()


def test_collect_node_unparseable_discovery_yields_no_expansion(
    tmp_path, monkeypatch
) -> None:
    responses = {
        "info json /state service vprn * oper-service-id": "not json at all",
    }
    _canned(monkeypatch, responses)

    result = collect_node(_sros_node(), tmp_path)

    node_dir = tmp_path / "r1"
    assert list(node_dir.glob("info_json_state_service_vprn_*_route-table.txt")) == []
    # The (unparseable) discovery output was still saved; no error -- an empty
    # or malformed enumeration just means "no instances".
    assert (node_dir / "info_json_state_service_vprn_oper-service-id.txt").is_file()
    assert not result.errors


def test_collect_node_no_dynamic_groups(tmp_path, monkeypatch) -> None:
    # A profile without dynamic groups behaves exactly like the static path.
    profile = VendorProfile(
        name="x",
        containerlab_kind="x",
        default_username="u",
        default_password="p",
        netmiko_device_type="t",
        interface_prefix="",
        interface_offset=0,
        show_commands=["show version"],
    )
    node = NodeInfo(name="n", kind="x", profile=profile, management_ip="1.2.3.4")
    _canned(monkeypatch, {"show version": "v1"})

    result = collect_node(node, tmp_path)

    assert (tmp_path / "n" / "show_version.txt").read_text() == "v1"
    assert result.files == ["show_version.txt"]


def test_collect_node_uses_one_connection(tmp_path, monkeypatch) -> None:
    # IOS XRv 6.0.1 refuses an SSH session opened within about a second of the
    # previous one closing, so every command shares one session.
    opened = _canned(monkeypatch, {})

    result = collect_node(_sros_node(), tmp_path)

    assert len(opened) == 1
    assert opened[0].disconnected
    assert len(result.files) > 1


def test_collect_node_connect_failure_is_recorded(tmp_path, monkeypatch) -> None:
    def _connect(node: NodeInfo, **kwargs) -> _FakeConnection:
        raise RuntimeError("no banner")

    monkeypatch.setattr(collector, "connect", _connect)

    result = collect_node(_sros_node(), tmp_path)

    assert result.files == []
    assert result.errors == ["connect: no banner"]


def test_collect_node_runs_session_commands_first(tmp_path, monkeypatch) -> None:
    # Session commands (e.g. IOS XR's "terminal exec prompt no-timestamp") run
    # before the show commands, and their output is not saved.
    profile = VendorProfile(
        name="x",
        containerlab_kind="x",
        default_username="u",
        default_password="p",
        netmiko_device_type="t",
        interface_prefix="",
        interface_offset=0,
        session_commands=["terminal exec prompt no-timestamp"],
        show_commands=["show version"],
    )
    node = NodeInfo(name="n", kind="x", profile=profile, management_ip="1.2.3.4")
    sent: list[str] = []

    def _answer(command: str) -> str:
        sent.append(command)
        return "v1"

    _fake_connect(monkeypatch, _answer)

    result = collect_node(node, tmp_path)

    assert sent == ["terminal exec prompt no-timestamp", "show version"]
    assert result.files == ["show_version.txt"]
    assert sorted(p.name for p in (tmp_path / "n").iterdir()) == ["show_version.txt"]


def test_collect_node_session_command_failure_is_recorded(
    tmp_path, monkeypatch
) -> None:
    profile = VendorProfile(
        name="x",
        containerlab_kind="x",
        default_username="u",
        default_password="p",
        netmiko_device_type="t",
        interface_prefix="",
        interface_offset=0,
        session_commands=["terminal exec prompt no-timestamp"],
        show_commands=["show version"],
    )
    node = NodeInfo(name="n", kind="x", profile=profile, management_ip="1.2.3.4")

    def _answer(command: str) -> str:
        if command.startswith("terminal"):
            raise RuntimeError("boom")
        return "v1"

    opened = _fake_connect(monkeypatch, _answer)

    result = collect_node(node, tmp_path)

    assert result.files == []
    assert result.errors == ["terminal exec prompt no-timestamp: boom"]
    assert opened[0].disconnected


def test_expanded_filenames_match_validator_glob() -> None:
    # The per-VPRN filenames the collector writes must match the pattern the
    # SrosValidator globs (info_json_state_service_vprn_<name>_route-table.txt
    # _interface.txt, and _bgp_neighbor.txt) so discovery flows straight through to validation.
    group = NOKIA_SRSIM.dynamic_command_groups[0]
    for template in group.command_templates:
        filename = command_to_filename(template.format(name="RED"))
        assert filename.startswith("info_json_state_service_vprn_RED_")
        assert filename.endswith(
            ("_route-table.txt", "_interface.txt", "_bgp_neighbor.txt")
        )


class _FortiosConnection:
    """A FortiGate stub that tracks the CLI context like the device does.

    In multi-VDOM mode, routing commands fail outside a VDOM and interface
    commands outside config global.
    """

    base_prompt = "fgt "

    def __init__(self, multi_vdom: bool) -> None:
        self.multi_vdom = multi_vdom
        self.context: list[str] = []
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.disconnected = False

    def send_command(
        self,
        command: str,
        read_timeout: int = 60,
        expect_string: str | None = None,
        cmd_verify: bool = True,
        strip_command: bool = True,
        strip_prompt: bool = True,
    ) -> str:
        output = self._run(command)
        # The device prompt after the command, e.g. 'fgt (root) #'.
        prompt = f"fgt ({self.context[-1]}) #" if self.context else "fgt #"
        received = f"{command}\n{output}\n{prompt}"
        if expect_string is not None:
            assert re.search(expect_string, received), (expect_string, received)
        return output if strip_command else received

    def strip_prompt(self, output: str) -> str:
        return output.rsplit("\n", 1)[0]

    def send_command_timing(self, command: str, read_timeout: int = 60) -> str:
        return self._run(command)

    def _run(self, command: str) -> str:
        self.calls.append((command, tuple(self.context)))
        if command in ("config global", "config vdom"):
            self.context = [command.split()[1]]
            return ""
        if command.startswith("edit "):
            self.context.append(command.split()[1])
            return ""
        if command == "end":
            self.context = []
            return ""
        if command == "get system status":
            mode = "multiple" if self.multi_vdom else "disable"
            return f"Virtual domain configuration: {mode}\n"
        if command == "get system vdom-property":
            return "== [ root ]\nname: root\n== [ vd2 ]\nname: vd2\n"
        needs = None
        if self.multi_vdom and command.startswith("get router"):
            needs = "vdom"
        if self.multi_vdom and command.startswith("get system interface"):
            needs = "global"
        if needs and (not self.context or self.context[0] != needs):
            return "command parse error\nCommand fail. Return code -61\n"
        return f"{command} in {'/'.join(self.context) or 'top'}"

    def disconnect(self) -> None:
        self.disconnected = True


def _fortios_node() -> NodeInfo:
    from lab_builder.config import FORTIGATE

    return NodeInfo(
        name="fgt",
        kind="fortinet_fortigate",
        profile=FORTIGATE,
        management_ip="172.20.20.2",
    )


def test_collect_fortios_multi_vdom(tmp_path, monkeypatch) -> None:
    conn = _FortiosConnection(multi_vdom=True)
    monkeypatch.setattr(collector, "connect", lambda node, **kwargs: conn)

    result = collect_node(_fortios_node(), tmp_path)

    assert result.errors == []
    node_dir = tmp_path / "fgt"
    assert (node_dir / "show.txt").read_text() == "show in top"
    assert (
        node_dir / "get_system_interface.txt"
    ).read_text() == "get system interface in global"
    for vdom in ("root", "vd2"):
        assert (
            node_dir / f"vdom_{vdom}_get_router_info_routing-table_all.txt"
        ).read_text() == f"get router info routing-table all in vdom/{vdom}"
    assert not (node_dir / "get_router_info_routing-table_all.txt").exists()
    assert conn.disconnected


def test_collect_fortios_without_vdoms(tmp_path, monkeypatch) -> None:
    conn = _FortiosConnection(multi_vdom=False)
    monkeypatch.setattr(collector, "connect", lambda node, **kwargs: conn)

    result = collect_node(_fortios_node(), tmp_path)

    assert result.errors == []
    node_dir = tmp_path / "fgt"
    assert (
        node_dir / "get_router_info_routing-table_all.txt"
    ).read_text() == "get router info routing-table all in top"
    assert not list(node_dir.glob("vdom_*"))
    assert all(context == () for _, context in conn.calls)


def _node(profile: VendorProfile) -> NodeInfo:
    return NodeInfo(name="n", kind="x", profile=profile, management_ip="1.2.3.4")


def _text_profile(*commands: str) -> VendorProfile:
    return VendorProfile(
        name="x",
        containerlab_kind="x",
        default_username="u",
        default_password="p",
        netmiko_device_type="t",
        interface_prefix="",
        interface_offset=0,
        show_commands=list(commands),
        config_command="show running-config",
    )


def _script(monkeypatch, outputs: dict[str, list]) -> list[_FakeConnection]:
    """Answer each command with its next scripted output; the last one repeats.

    An exception in the script is raised instead of returned. Unlisted
    commands return "{}".
    """

    def _answer(command: str) -> str:
        queue = outputs.get(command, ["{}"])
        output = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(output, Exception):
            raise output
        return output

    return _fake_connect(monkeypatch, _answer)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{master:0}",
        "set system host-name r1",
        '{"route-information": [',
        RuntimeError("The command echo was not detected"),
    ],
)
def test_bad_output_is_collected_again_on_a_new_connection(
    tmp_path, monkeypatch, bad
) -> None:
    command = "show route | display json"
    opened = _script(monkeypatch, {command: [bad, '{"ok": 1}']})

    result = collect_node(_node(_text_profile(command)), tmp_path)

    assert result.errors == []
    assert (tmp_path / "n" / command_to_filename(command)).read_text() == '{"ok": 1}'
    assert len(opened) == 2
    assert all(conn.disconnected for conn in opened)


def test_json_followed_by_routing_engine_banner_is_accepted(
    tmp_path, monkeypatch
) -> None:
    command = "show version | display json"
    opened = _script(monkeypatch, {command: ['{"ok": 1}\n\n{master:0}']})

    result = collect_node(_node(_text_profile(command)), tmp_path)

    assert result.errors == []
    assert result.files == [command_to_filename(command)]
    assert len(opened) == 1


@pytest.mark.parametrize(
    "command, bad",
    [
        ("show route | display json", "error: syntax error"),
        ("show route | display json", RuntimeError("boom")),
        ("show running-config", ""),
    ],
)
def test_output_that_stays_bad_is_an_error_and_not_kept(
    tmp_path, monkeypatch, command, bad
) -> None:
    opened = _script(monkeypatch, {command: [bad]})
    # Left by an earlier collection into the same directory.
    stale = tmp_path / "n" / command_to_filename(command)
    stale.parent.mkdir()
    stale.write_text("stale")

    result = collect_node(_node(_text_profile(command, "show version")), tmp_path)

    assert len(result.errors) == 1
    assert result.errors[0].startswith(f"{command}: ")
    assert not stale.exists()
    assert result.files == ["show_version.txt"]
    assert len(opened) == collector.COMMAND_ATTEMPTS


def test_vsrx_missing_routing_table_is_collected(tmp_path, monkeypatch) -> None:
    command = "show route table bgp.evpn.0 extensive | display json"
    opened = _script(monkeypatch, {command: [_VSRX_NO_TABLE]})

    result = collect_node(_node(_text_profile(command)), tmp_path)

    assert result.errors == []
    assert result.files == [command_to_filename(command)]
    assert len(opened) == 1


def test_text_output_that_stays_empty_is_kept(tmp_path, monkeypatch) -> None:
    # "show ip ospf neighbor" prints nothing on a device without OSPF.
    command = "show ip ospf neighbor"
    opened = _script(monkeypatch, {command: [""]})

    result = collect_node(_node(_text_profile(command)), tmp_path)

    assert result.errors == []
    assert (tmp_path / "n" / command_to_filename(command)).read_text() == ""
    assert len(opened) == 2


def test_new_connection_runs_session_commands_again(tmp_path, monkeypatch) -> None:
    sent: list[str] = []
    outputs = iter(["", "version"])

    def _answer(command: str) -> str:
        sent.append(command)
        return next(outputs) if command == "show version" else "text"

    _fake_connect(monkeypatch, _answer)

    result = collect_node(_node(CISCO_XRV), tmp_path)

    assert result.errors == []
    session = "terminal exec prompt no-timestamp"
    assert sent[:5] == [
        session,
        "show running-config",
        "show version",
        session,
        "show version",
    ]


def test_failed_reconnect_is_finished_before_the_next_command(
    tmp_path, monkeypatch
) -> None:
    sent: list[str] = []

    def _answer(command: str) -> str:
        sent.append(command)
        # The session command fails on every session but the first and last.
        if command == "terminal length 0" and 1 < len(opened) < 4:
            raise RuntimeError("boom")
        if command == "show one":
            raise RuntimeError("boom")
        return "text"

    opened = _fake_connect(monkeypatch, _answer)
    profile = replace(
        _text_profile("show one", "show two"),
        session_commands=["terminal length 0"],
    )

    result = collect_node(_node(profile), tmp_path)

    assert result.errors == ["show one: terminal length 0: boom"]
    assert sent[-2:] == ["terminal length 0", "show two"]


def test_new_connection_reenters_fortios_vdom(tmp_path, monkeypatch) -> None:
    command = "get router info bgp summary"
    opened: list[_FortiosConnection] = []

    class _DropsOnce(_FortiosConnection):
        def _run(self, sent: str) -> str:
            output = super()._run(sent)
            if len(opened) == 1 and sent == command and "vd2" in self.context:
                raise OSError("Socket is closed")
            return output

    def _connect(node: NodeInfo, **kwargs) -> _FortiosConnection:
        opened.append(_DropsOnce(multi_vdom=True))
        return opened[-1]

    monkeypatch.setattr(collector, "connect", _connect)

    result = collect_node(_fortios_node(), tmp_path)

    assert result.errors == []
    path = tmp_path / "fgt" / f"vdom_vd2_{command_to_filename(command)}"
    assert path.read_text() == f"{command} in vdom/vd2"
    assert len(opened) == 2


@pytest.mark.parametrize("subcommand", ["collect", "recollect"])
def test_cli_exits_nonzero_on_collection_errors(
    tmp_path, monkeypatch, subcommand
) -> None:
    _script(monkeypatch, {"show route | display json": [""]})
    monkeypatch.setattr(cli.clab, "inspect", lambda t: [_node(VJUNOS_ROUTER)])
    node_args = ["n"] if subcommand == "recollect" else []
    monkeypatch.setattr(
        "sys.argv",
        ["lab_builder", subcommand, "t.yml", *node_args, "--output-dir", str(tmp_path)],
    )

    with pytest.raises(SystemExit) as e:
        cli.main()

    assert e.value.code == 1


class _ChunkedSsh:
    """A paramiko channel stub that delivers one chunk per recv."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    def recv_ready(self) -> bool:
        return bool(self._chunks)

    def recv(self, size: int) -> bytes:
        return self._chunks.pop(0)


def _connect_chunked(monkeypatch, chunks: list[bytes]) -> None:
    """Connect through netmiko's decoding of the chunks an SSH channel reads."""

    def connect_handler(**kwargs) -> _FakeConnection:
        encoding = kwargs.get("encoding", "utf-8")
        return _FakeConnection(
            lambda command: SSHChannel(_ChunkedSsh(chunks), encoding).read_channel()
        )

    monkeypatch.setattr(device, "ConnectHandler", connect_handler)


@pytest.mark.parametrize(
    "chunks, not_utf8",
    [
        # A lone lead byte, as Junos stores it after truncating a curly quote.
        ([b'description "\xe2"'], True),
        # One character split across two reads.
        ([b'description "\xe2\x80', b'\x9d"'], False),
        (['description "caf\u00e9"'.encode()], False),
    ],
)
def test_collect_keeps_the_bytes_the_device_sent(
    tmp_path, monkeypatch, capsys, chunks: list[bytes], not_utf8: bool
) -> None:
    _connect_chunked(monkeypatch, chunks)
    profile = replace(VJUNOS_ROUTER, show_commands=["show x"], session_commands=[])

    [result] = collect_all([_node(profile)], tmp_path)

    filename = command_to_filename("show x")
    assert (tmp_path / "n" / filename).read_bytes() == b"".join(chunks)
    out = capsys.readouterr().out
    assert (f"{filename} is not valid UTF-8" in out) == not_utf8
    assert f"{int(not_utf8)} files not valid UTF-8" in out


def _run_cli(monkeypatch, subcommand: str, tmp_path, nodes, checks: dict) -> int:
    """Run collect or recollect beside a checks.yaml. Returns the exit code.

    recollect takes the first node.
    """
    (tmp_path / "checks.yaml").write_text(yaml.safe_dump(checks))
    monkeypatch.setattr(cli.clab, "inspect", lambda t: nodes)
    node_args = [nodes[0].name] if subcommand == "recollect" else []
    argv = ["lab_builder", subcommand, str(tmp_path / "topology.clab.yml")]
    argv += [*node_args, "--output-dir", str(tmp_path / "out")]
    monkeypatch.setattr("sys.argv", argv)
    try:
        cli.main()
    except SystemExit as e:
        assert isinstance(e.code, int)
        return e.code
    return 0


def _named(name: str, profile: VendorProfile) -> NodeInfo:
    return NodeInfo(name=name, kind="x", profile=profile, management_ip="1.2.3.4")


@pytest.mark.parametrize("subcommand", ["collect", "recollect"])
def test_cli_collects_the_commands_a_lab_names(
    tmp_path, monkeypatch, subcommand
) -> None:
    sent: list[str] = []

    def _answer(command: str) -> str:
        sent.append(command)
        return "text"

    _fake_connect(monkeypatch, _answer)
    profile = _text_profile("show version")
    nodes = [_named("r1", profile), _named("r2", profile)]
    command = "show ip bgp neighbors 10.0.12.2"
    checks = {
        "collect": [
            {"node": "r1", "command": command},
            {"node": "r2", "command": "show r2"},
        ]
    }

    assert _run_cli(monkeypatch, subcommand, tmp_path, nodes, checks) == 0

    path = tmp_path / "out" / "r1" / "show_ip_bgp_neighbors_10.0.12.2.txt"
    assert path.read_text() == "text"
    r2 = [] if subcommand == "recollect" else ["show version", "show r2"]
    assert sent == ["show version", command, *r2]


@pytest.mark.parametrize("subcommand", ["collect", "recollect"])
@pytest.mark.parametrize(
    "entries, node, command",
    [
        ([("r9", "show clock")], "r9", "show clock"),
        ([("r1", "show version")], "r1", "show version"),
        ([("r1", "show a b"), ("r1", "show a/b")], "r1", "show a/b"),
        ([("r1", "show clock"), ("r1", "show clock")], "r1", "show clock"),
        # An error on another node also stops recollect of r1.
        ([("r2", "show version")], "r2", "show version"),
    ],
)
def test_cli_rejects_a_bad_entry_before_collecting(
    tmp_path, monkeypatch, capsys, subcommand, entries, node, command
) -> None:
    opened = _canned(monkeypatch, {})
    profile = _text_profile("show version")
    nodes = [_named("r1", profile), _named("r2", profile)]
    checks = {"collect": [{"node": n, "command": c} for n, c in entries]}

    assert _run_cli(monkeypatch, subcommand, tmp_path, nodes, checks) == 1

    out = capsys.readouterr().out
    assert f"{node}: {command}: " in out
    assert opened == []


def test_a_name_taken_by_a_dynamic_group_is_an_error(tmp_path, monkeypatch) -> None:
    command = 'info json /state service vprn "RED" route-table'
    sent: list[str] = []

    def _answer(sent_command: str) -> str:
        sent.append(sent_command)
        if sent_command.endswith("oper-service-id"):
            return _VPRN_DISCOVERY_JSON
        return "{}"

    _fake_connect(monkeypatch, _answer)

    result = collect_node(_sros_node(), tmp_path, [ExtraCommand(command)])

    assert result.errors == [
        f"{command}: {command_to_filename(command)} is already taken on r1"
    ]
    assert sent.count(command) == 1


@pytest.mark.parametrize("multi_vdom", [False, True])
def test_collect_fortios_runs_extra_commands_at_the_top_level(
    tmp_path, monkeypatch, multi_vdom
) -> None:
    conn = _FortiosConnection(multi_vdom=multi_vdom)
    monkeypatch.setattr(collector, "connect", lambda node, **kwargs: conn)

    result = collect_node(_fortios_node(), tmp_path, [ExtraCommand("get system arp")])

    assert result.errors == []
    assert (tmp_path / "fgt" / "get_system_arp.txt").read_text() == (
        "get system arp in top"
    )
    assert conn.calls[-1] == ("get system arp", ())


def test_load_extra_commands_adds_packet_checks(tmp_path) -> None:
    packet = {
        "type": "packet_tracer",
        "node": "asa",
        "interface": "outside",
        "protocol": "tcp",
        "source": "10.0.0.1",
        "source_port": 1234,
        "destination": "10.0.1.1",
        "destination_port": 80,
    }
    lookup = {
        "type": "policy_lookup",
        "node": "fgt",
        "interface": "port2",
        "protocol": "tcp",
        "source": "10.0.0.1",
        "source_port": 1234,
        "destination": "10.0.1.1",
        "destination_port": 80,
    }
    checks = [
        packet,
        {**packet, "action": "drop"},
        lookup,
        # validate reports these as not implemented.
        {**packet, "node": "fgt"},
        {**lookup, "node": "asa"},
        {**packet, "node": "absent"},
    ]
    (tmp_path / "checks.yaml").write_text(yaml.safe_dump({"checks": checks}))
    nodes = [_named("asa", CISCO_ASAV), _named("fgt", FORTIGATE)]

    assert load_extra_commands(tmp_path / "topology.clab.yml", nodes) == {
        "asa": [
            ExtraCommand("packet-tracer input outside tcp 10.0.0.1 1234 10.0.1.1 80")
        ],
        "fgt": [
            ExtraCommand(
                "diagnose firewall iprope lookup 10.0.0.1 1234 10.0.1.1 80 tcp port2"
            )
        ],
    }


def test_load_extra_commands_of_a_merged_asa_lab() -> None:
    source = Path(__file__).parents[2] / "snapshots/asa_access_group_global/source"
    nodes = [_named("asa1", CISCO_ASAV)]

    commands = load_extra_commands(source / "topology.clab.yml", nodes)

    filenames = {c.filename for c in commands["asa1"]}
    assert len(filenames) == 5
    assert all(f.startswith("packet-tracer_input_") for f in filenames)


def test_load_extra_commands_without_checks_file(tmp_path) -> None:
    assert load_extra_commands(tmp_path / "topology.clab.yml", []) == {}
