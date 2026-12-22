"""Tests for lab_builder.collector, focused on dynamic command expansion."""

from __future__ import annotations

import re

import lab_builder.collector as collector
from lab_builder.collector import collect_node
from lab_builder.config import (
    NOKIA_SRSIM,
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

    def _connect(node: NodeInfo) -> _FakeConnection:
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
        'info json /state service vprn "BLUE" route-table': '{"blue-rt": true}',
        'info json /state service vprn "BLUE" interface *': '{"blue-if": true}',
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
    def _connect(node: NodeInfo) -> _FakeConnection:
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
    # and _interface.txt) so discovery flows straight through to validation.
    group = NOKIA_SRSIM.dynamic_command_groups[0]
    for template in group.command_templates:
        filename = command_to_filename(template.format(name="RED"))
        assert filename.startswith("info_json_state_service_vprn_RED_")
        assert filename.endswith(("_route-table.txt", "_interface.txt"))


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
        self, command: str, read_timeout: int = 60, expect_string: str | None = None
    ) -> str:
        output = self._run(command)
        if expect_string is not None:
            # The device prompt after the command, e.g. 'fgt (root) #'.
            prompt = f"fgt ({self.context[-1]}) #" if self.context else "fgt #"
            assert re.search(expect_string, prompt), (expect_string, prompt)
        return output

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
    monkeypatch.setattr(collector, "connect", lambda node: conn)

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
    monkeypatch.setattr(collector, "connect", lambda node: conn)

    result = collect_node(_fortios_node(), tmp_path)

    assert result.errors == []
    node_dir = tmp_path / "fgt"
    assert (
        node_dir / "get_router_info_routing-table_all.txt"
    ).read_text() == "get router info routing-table all in top"
    assert not list(node_dir.glob("vdom_*"))
    assert all(context == () for _, context in conn.calls)
