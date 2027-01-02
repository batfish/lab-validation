"""Tests for lab_builder.config helpers."""

from __future__ import annotations

import pytest

from lab_builder.config import (
    AOSCX,
    CRPD,
    FRR,
    NOKIA_SRSIM,
    VJUNOS_EVOLVED,
    VJUNOS_ROUTER,
    VJUNOS_SWITCH,
    VSRX,
    VendorProfile,
    command_to_filename,
    get_profile,
)
from lab_validation.validators.FrrValidator import FrrValidator
from lab_validation.validators.JunosValidator import JunosValidator


class TestCommandToFilename:
    def test_spaces_become_underscores(self) -> None:
        assert command_to_filename("show version") == "show_version.txt"

    def test_pipe_convention_preserved(self) -> None:
        # Junos/EOS piped JSON commands keep the "|" token.
        assert (
            command_to_filename("show route | display json")
            == "show_route_|_display_json.txt"
        )

    def test_hyphen_preserved(self) -> None:
        assert command_to_filename("show running-config") == "show_running-config.txt"

    def test_state_path_slashes_collapse(self) -> None:
        # SR OS state paths contain "/"; it must NOT leak into the filename and
        # create a spurious subdirectory.
        assert (
            command_to_filename("info /state router bgp neighbor json")
            == "info_state_router_bgp_neighbor_json.txt"
        )

    def test_no_leading_underscore_from_slash(self) -> None:
        assert command_to_filename("/state system") == "state_system.txt"

    def test_quotes_and_wildcard_stripped(self) -> None:
        # SR OS list paths use quoted keys and a "*" wildcard; neither is filename-safe.
        assert (
            command_to_filename('info /state router "Base" interface *')
            == "info_state_router_Base_interface.txt"
        )

    def test_sros_profile_filenames_are_flat_and_unique(self) -> None:
        names = [command_to_filename(c) for c in NOKIA_SRSIM.show_commands]
        assert all("/" not in n for n in names), names
        assert len(set(names)) == len(names), "filename collision"


class TestNokiaSrsimProfile:
    def test_no_hardcoded_vprn_name_in_show_commands(self) -> None:
        # VPRN state is collected dynamically (the names are discovered from the
        # device), so no specific VPRN name -- formerly the literal "red" -- may
        # be baked into the static command list.
        for cmd in NOKIA_SRSIM.show_commands:
            assert "service vprn" not in cmd, cmd

    def test_vprn_discovery_group_is_wired(self) -> None:
        groups = NOKIA_SRSIM.dynamic_command_groups
        assert len(groups) == 1
        group = groups[0]
        # Discovery enumerates names from the state tree's vprn list.
        assert group.discovery_command.startswith("info json /state service vprn *")
        assert group.discovery_json_key == "nokia-state:vprn"
        assert group.name_field == "service-name"
        # Each template has a single {name} slot and targets the per-VPRN state
        # paths the SrosValidator consumes.
        templates = group.command_templates
        assert any("route-table" in t for t in templates)
        assert any("interface *" in t for t in templates)
        assert any("bgp neighbor *" in t for t in templates)
        for t in templates:
            assert t.count("{name}") == 1, t
            assert t.format(name="RED").startswith(
                'info json /state service vprn "RED" '
            )

    def test_state_commands_use_info_json_with_modifier_before_path(self) -> None:
        # SR OS JSON output is `info json /state ...` -- the `json` modifier comes
        # BEFORE the path. Putting it AFTER (`info /state ... json`) makes SR OS parse
        # `json` as an element name and fail with "Unknown element 'json'"; that bug is
        # what produced the (wrong) "SR-SIM has no JSON" finding. Guard against its return.
        state_cmds = [c for c in NOKIA_SRSIM.show_commands if "/state" in c]
        assert state_cmds, "expected SR OS state-capture commands"
        for cmd in state_cmds:
            assert cmd.startswith("info json /state"), cmd
            assert not cmd.rstrip().endswith(" json"), (
                f"json must precede the path: {cmd}"
            )


def test_aoscx_profile_maps_first_data_link() -> None:
    assert AOSCX.containerlab_kind == "aruba_aoscx"
    assert AOSCX.interface_prefix == "1/1/"
    assert AOSCX.interface_offset == 1
    assert AOSCX.netmiko_device_type == "aruba_aoscx"


def test_vsrx_profile() -> None:
    profile = get_profile("juniper_vsrx")
    assert profile is VSRX
    assert profile.name == "junos"
    # eth1 is ge-0/0/0; fxp0 takes eth0.
    assert f"{profile.interface_prefix}{profile.interface_offset}" == "ge-0/0/0"
    # All of vJunos-router's commands but the one for bridge domains.
    assert profile.show_commands == [
        c
        for c in VJUNOS_ROUTER.show_commands
        if c != "show bridge domain | display json"
    ]


def test_frr_profile() -> None:
    assert get_profile("frr") is FRR
    assert FRR.ssh_use_keys
    # CumulusFrrValidator and FrrValidator read these filenames.
    names = {command_to_filename(c) for c in FRR.show_commands}
    assert "vtysh_-c_'show_ip_route_vrf_all_json'.txt" in names
    assert "vtysh_-c_'show_interface_vrf_all'.txt" in names
    assert FrrValidator.SHOW_EVPN_TYPE5_FILENAME_TXT in names
    assert FrrValidator.SHOW_EVPN_TYPE3_FILENAME_TXT in names
    assert FRR.config_command in FRR.show_commands


@pytest.mark.parametrize(
    "profile", [VJUNOS_ROUTER, VJUNOS_SWITCH, VJUNOS_EVOLVED, VSRX, CRPD]
)
def test_junos_profiles_collect_evpn_extensive(profile: VendorProfile) -> None:
    names = {command_to_filename(c) for c in profile.show_commands}
    assert JunosValidator.SHOW_EVPN_ROUTE_EXTENSIVE_FILENAME in names


def test_junos_vlan_port_commands() -> None:
    """Only vJunos-router and vJunos-switch list the ports of a VLAN."""
    commands = {
        "show bridge domain | display json": [VJUNOS_ROUTER],
        "show vlans | display json": [VJUNOS_SWITCH],
    }
    for command, profiles in commands.items():
        assert [
            p
            for p in (VJUNOS_ROUTER, VJUNOS_SWITCH, VJUNOS_EVOLVED, VSRX, CRPD)
            if command in p.show_commands
        ] == profiles
