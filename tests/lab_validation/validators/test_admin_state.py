"""A shut down interface that Batfish has as admin up fails.

Each case is inactive in Batfish, so `active` agrees with the device whether or
not Batfish read the shutdown.
"""

import json
from pathlib import Path

import pytest

from lab_validation.parsers.arista.commands.interfaces import parse_interface
from lab_validation.parsers.frr.commands.interfaces import (
    parse_show_interface as parse_frr_interfaces,
)
from lab_validation.parsers.iosxr.commands.interfaces import (
    parse_show_interfaces as parse_iosxr_interfaces,
)
from lab_validation.parsers.junos.commands.interfaces import (
    parse_show_interfaces_json as parse_junos_interfaces,
)
from lab_validation.parsers.nxos.commands.interfaces import (
    parse_show_interface as parse_nxos_interfaces,
)
from lab_validation.parsers.sonic.commands.interfaces import (
    parse_show_interfaces_status,
)
from lab_validation.validators.AristaValidator import AristaValidator
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.CumulusFrrValidator import CumulusFrrValidator
from lab_validation.validators.IosValidator import IosValidator
from lab_validation.validators.IosXrValidator import IosXrValidator
from lab_validation.validators.JunosValidator import JunosValidator
from lab_validation.validators.NxosValidator import NxosValidator
from lab_validation.validators.SonicValidator import SonicValidator


def _batfish(
    name: str, admin_up: bool | None, active: bool = False
) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        active=active,
        admin_up=admin_up,
        all_prefixes=[],
        allowed_vlans=None,
        bandwidth=10**9,
        description=None,
        mtu=1500,
        speed=10**9,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )


def _eos(name: str, status: str, batfish_admin_up: bool) -> dict:
    device = parse_interface(
        {
            "name": name,
            "mtu": 1500,
            "bandwidth": 10**9,
            "interfaceStatus": status,
            "lineProtocolStatus": "up" if status == "connected" else "down",
            "interfaceAddress": [],
        }
    )
    diffs = AristaValidator._compare_all_interfaces(
        [device], [_batfish(name, batfish_admin_up)]
    )
    return diffs.get(name.lower(), {})


def _junos(admin: str, batfish_admin_up: bool) -> dict:
    (device,) = parse_junos_interfaces(
        json.dumps(
            {
                "interface-information": [
                    {
                        "physical-interface": [
                            {
                                "name": [{"data": "ge-0/0/0"}],
                                "admin-status": [{"data": admin}],
                                "oper-status": [{"data": "down"}],
                                "bandwidth": [{"data": "1000mbps"}],
                                "mtu": [{"data": "1500"}],
                            }
                        ]
                    }
                ]
            }
        )
    )
    return JunosValidator._compare_interfaces(
        device, _batfish("ge-0/0/0", batfish_admin_up)
    )


def _nxos(state_lines: str, batfish_admin_up: bool) -> dict:
    name = state_lines.split()[0]
    (device,) = parse_nxos_interfaces(
        f"""{state_lines}
  MTU 1500 bytes, BW 1000000 Kbit, DLY 10 usec
  Encapsulation ARPA
"""
    )
    batfish = _batfish(name, batfish_admin_up)
    return NxosValidator._compare_interfaces(device, batfish)


def _frr(state: str, batfish_admin_up: bool) -> dict:
    (device,) = parse_frr_interfaces(
        f"""Interface swp1 is {state}
  index 3 metric 0 mtu 1500 speed 1000
"""
    )
    return CumulusFrrValidator._compare_interfaces(
        device, _batfish("swp1", batfish_admin_up)
    )


def _sonic(admin: str, batfish_admin_up: bool, tmp_path: Path) -> dict:
    status = f"""\
  Interface  Speed    MTU    Oper    Admin
-----------  -----  -----  ------  -------
  Ethernet0     1G   1500    down  {admin:>7}
"""
    assert len(parse_show_interfaces_status(status)) == 1
    (tmp_path / SonicValidator.SHOW_INTERFACES_STATUS_FILENAME).write_text(status)
    diffs = SonicValidator(tmp_path).validate_interface_properties(
        [_batfish("Ethernet0", batfish_admin_up)], frozenset()
    )
    return diffs.get("batfish_mismatch", {}).get("Ethernet0", {})


def _ios(state: str, batfish_admin_up: bool, tmp_path: Path) -> dict:
    (tmp_path / "show_interfaces.txt").write_text(
        f"""GigabitEthernet0/1 is {state}, line protocol is down
  Hardware is iGbE, address is 0000.0000.0001 (bia 0000.0000.0001)
  MTU 1500 bytes, BW 1000000 Kbit/sec, DLY 10 usec,
"""
    )
    diffs = IosValidator(tmp_path).validate_interface_properties(
        [_batfish("GigabitEthernet0/1", batfish_admin_up)], frozenset()
    )
    return diffs.get("GigabitEthernet0/1", {})


def _iosxr(state: str, batfish_admin_up: bool) -> dict:
    (device,) = parse_iosxr_interfaces(
        f"""GigabitEthernet0/0/0/0 is {state}, line protocol is {state}
  Interface state transitions: 0
  Hardware is GigabitEthernet, address is 0000.0000.0001
  MTU 1514 bytes, BW 1000000 Kbit (Max: 1000000 Kbit)
"""
    )
    return IosXrValidator._compare_interfaces(
        device, _batfish("GigabitEthernet0/0/0/0", batfish_admin_up)
    )


NXOS_SHUT = [
    "Ethernet1/1 is down (Administratively down)\nadmin state is down, ",
    "Vlan10 is down (Administratively down), line protocol is down",
]
NXOS_LINE_DOWN = [
    "Ethernet1/1 is down (Link not connected)\nadmin state is up, ",
    "Vlan10 is down (VLAN/BD is down), line protocol is down",
    "Vlan10 is down (VLAN/BD does not exist), line protocol is down",
]


def _admin_up_failure(diff: dict) -> None:
    assert diff == {"admin_up": "Batfish: True, device: False"}


def test_eos_shut() -> None:
    _admin_up_failure(_eos("Ethernet1", "disabled", True))
    assert _eos("Ethernet1", "disabled", False) == {}


@pytest.mark.parametrize("status", ["notconnect", "errdisabled"])
def test_eos_line_down(status: str) -> None:
    assert _eos("Ethernet1", status, True) == {}


def test_eos_management() -> None:
    # Only the admin state: the device is connected and Batfish has it inactive.
    assert _eos("Management1", "connected", True) == {}
    assert _eos("Management1", "connected", False) == {
        "admin_up": "Batfish: False, device: True"
    }
    _admin_up_failure(_eos("Management1", "disabled", True))


def test_junos_shut() -> None:
    _admin_up_failure(_junos("down", True))
    assert _junos("down", False) == {}


def test_junos_line_down() -> None:
    assert _junos("up", True) == {}


@pytest.mark.parametrize("state_lines", NXOS_SHUT)
def test_nxos_shut(state_lines: str) -> None:
    _admin_up_failure(_nxos(state_lines, True))
    assert _nxos(state_lines, False) == {}


@pytest.mark.parametrize("state_lines", NXOS_LINE_DOWN)
def test_nxos_line_down(state_lines: str) -> None:
    assert _nxos(state_lines, True) == {}


def test_frr_shut() -> None:
    _admin_up_failure(_frr("down", True))
    assert _frr("down", False) == {}


def test_frr_line_down() -> None:
    assert _frr("up, line protocol is down", True) == {}


def test_sonic_shut(tmp_path: Path) -> None:
    _admin_up_failure(_sonic("down", True, tmp_path))
    assert _sonic("down", False, tmp_path) == {}


def test_sonic_line_down(tmp_path: Path) -> None:
    assert _sonic("up", True, tmp_path) == {}


def test_ios_shut(tmp_path: Path) -> None:
    _admin_up_failure(_ios("administratively down", True, tmp_path))
    assert _ios("administratively down", False, tmp_path) == {}


def test_ios_line_down(tmp_path: Path) -> None:
    assert _ios("down", True, tmp_path) == {}


def test_iosxr_shut() -> None:
    _admin_up_failure(_iosxr("administratively down", True))
    assert _iosxr("administratively down", False) == {}


def test_iosxr_line_down() -> None:
    assert _iosxr("down", True) == {}


def test_no_batfish_admin_state_passes() -> None:
    (device,) = parse_frr_interfaces(
        "Interface swp1 is down\n  index 3 metric 0 mtu 1500 speed 1000\n"
    )
    assert CumulusFrrValidator._compare_interfaces(device, _batfish("swp1", None)) == {}
