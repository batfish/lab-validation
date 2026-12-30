from pathlib import Path

import attr
import pytest
from pybatfish.datamodel import NextHopInterface, NextHopIp

from lab_validation.parsers.common.exceptions import UnrecognizedLinesError
from lab_validation.validators import AsaValidator
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute

_SHOW_INTERFACE = """Interface GigabitEthernet0/0 "test", is up, line protocol is up
  Hardware is i82540EM rev03, BW 1000 Mbps, DLY 10 usec
\tIP address 10.0.1.1, subnet mask 255.255.255.248
Interface Management0/0 "management", is up, line protocol is up
  Hardware is i82540EM rev03, BW 1000 Mbps, DLY 10 usec
\tIP address 10.0.0.15, subnet mask 255.255.255.0
"""

_SHOW_ROUTE = """Codes: L - local, C - connected, S - static
Gateway of last resort is 10.0.0.2 to network 0.0.0.0

S*    0.0.0.0 0.0.0.0 [1/0] via 10.0.0.2, management
C        10.0.1.0 255.255.255.248 is directly connected, test
S        10.255.1.0 255.255.255.0 [1/0] via 10.0.1.2, test
"""


def _interface(name: str, address: str, active: bool = True) -> InterfaceProperties:
    return InterfaceProperties(
        name=name,
        active=active,
        all_prefixes=[address],
        allowed_vlans=None,
        bandwidth=1_000_000_000,
        description=None,
        mtu=1500,
        speed=1_000_000_000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )


_CONNECTED = MainRibRoute(
    vrf="default",
    network="10.0.1.0/29",
    next_hop=NextHopInterface("test"),
    protocol="connected",
    metric=0,
    admin=0,
    tag=None,
)
_STATIC = attr.evolve(
    _CONNECTED,
    network="10.255.1.0/24",
    next_hop=NextHopIp("10.0.1.2"),
    protocol="static",
    admin=1,
)


@pytest.fixture
def validator(tmp_path: Path) -> AsaValidator:
    (tmp_path / "show_interface.txt").write_text(_SHOW_INTERFACE)
    (tmp_path / "show_route.txt").write_text(_SHOW_ROUTE)
    (tmp_path / "show_bgp.txt").write_text("% BGP not active")
    return AsaValidator(tmp_path)


def test_interface_properties(validator: AsaValidator) -> None:
    # Batfish's management interface is inactive, and is not compared.
    management = _interface("management", "10.0.0.15/24", active=False)
    test = _interface("test", "10.0.1.1/29")
    assert validator.validate_interface_properties([test, management], set()) == {}

    wrong = attr.evolve(test, active=False, bandwidth=1, all_prefixes=["10.0.1.3/29"])
    diffs = validator.validate_interface_properties([wrong], set())
    assert set(diffs) == {"test"}
    assert set(diffs["test"]) == {"active", "bandwidth", "ipv4 address"}


def test_interface_properties_missing_and_extra(validator: AsaValidator) -> None:
    other = _interface("other", "10.0.9.1/24")
    diffs = validator.validate_interface_properties([other], set())
    assert set(diffs) == {"test", "other"}


def test_main_rib_routes(validator: AsaValidator) -> None:
    assert validator.validate_main_rib_routes([_CONNECTED, _STATIC]) == {}

    management = attr.evolve(
        _CONNECTED,
        network="10.0.0.0/24",
        next_hop=NextHopInterface("management"),
    )
    assert validator.validate_main_rib_routes([_CONNECTED, _STATIC, management]) == {}

    wrong = attr.evolve(_STATIC, next_hop=NextHopIp("10.0.1.3"))
    assert len(validator.validate_main_rib_routes([_CONNECTED, wrong])) == 1
    # One missing from Batfish.
    assert len(validator.validate_main_rib_routes([_CONNECTED])) == 1


def test_bgp_rib_routes(validator: AsaValidator, tmp_path: Path) -> None:
    assert validator.validate_bgp_rib_routes([]) == {}

    route = BgpRibRoute(
        vrf="default",
        network="10.9.0.0/24",
        next_hop=NextHopIp("10.0.1.2"),
        protocol="bgp",
        metric=0,
        as_path=(65001,),
        local_preference=100,
        communities=(),
        origin_protocol=None,
        origin_type="igp",
        weight=0,
        tag=None,
    )
    assert len(validator.validate_bgp_rib_routes([route])) == 1

    (tmp_path / "show_bgp.txt").write_text("BGP table version is 2")
    with pytest.raises(UnrecognizedLinesError):
        validator.validate_bgp_rib_routes([])
