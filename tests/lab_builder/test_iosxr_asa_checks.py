"""Tests for Cisco IOS XR and ASA health check parsing.

Fixtures are IOS XRv 6.0.1 and ASAv 9.5(2)204 output captured under
containerlab.
"""

from __future__ import annotations

import pytest

from lab_builder import health
from lab_builder.config import CISCO_ASAV, CISCO_XRV, CISCO_XRV9K, VendorProfile
from lab_builder.models import NodeInfo

XR_BGP_NEIGHBORS = """\

BGP neighbor is 10.0.12.2
 Remote AS 65002, local AS 65001, external link
 Remote router ID 2.2.2.2
  BGP state = Established, up for 00:07:04
  NSR State: None

BGP neighbor is 10.0.13.2
 Remote AS 65003, local AS 65001, external link
 Remote router ID 0.0.0.0
  BGP state = Active
  NSR State: None
"""

ASA_BGP_NEIGHBORS = """\

BGP neighbor is 10.0.13.1,  context single_vf,  remote AS 65001, external link
  BGP version 4, remote router ID 1.1.1.1
  BGP state = Established, up for 00:11:30
  Last read 00:00:26, last write 00:00:37, hold time is 180, keepalive interval is 60 seconds
"""


def _node(
    profile: VendorProfile, output_by_command: dict[str, str], monkeypatch
) -> NodeInfo:
    def fake_run(node: NodeInfo, command: str, timeout: int = 60) -> str:
        return output_by_command[command]

    monkeypatch.setattr(health, "run_command", fake_run)
    return NodeInfo(
        name="r1",
        kind=profile.containerlab_kind,
        profile=profile,
        management_ip="172.20.20.2",
    )


def test_bgp_neighbor_states_xr() -> None:
    assert health.iosxe_bgp_neighbor_states(XR_BGP_NEIGHBORS) == {
        "10.0.12.2": ["Established"],
        "10.0.13.2": ["Active"],
    }


@pytest.mark.parametrize("profile", [CISCO_XRV, CISCO_XRV9K])
def test_health_bgp_xr(profile: VendorProfile, monkeypatch) -> None:
    node = _node(profile, {"show bgp all all neighbors": XR_BGP_NEIGHBORS}, monkeypatch)
    assert health.check_bgp_established(node) is False

    established = XR_BGP_NEIGHBORS.replace(
        "BGP state = Active", "BGP state = Established"
    )
    node = _node(profile, {"show bgp all all neighbors": established}, monkeypatch)
    assert health.check_bgp_established(node) is True

    node = _node(profile, {"show bgp all all neighbors": ""}, monkeypatch)
    assert health.check_bgp_established(node) is None


def test_health_bgp_asa(monkeypatch) -> None:
    node = _node(CISCO_ASAV, {"show bgp neighbors": ASA_BGP_NEIGHBORS}, monkeypatch)
    assert health.check_bgp_established(node) is True

    idle = ASA_BGP_NEIGHBORS.replace("Established, up for 00:11:30", "Idle")
    node = _node(CISCO_ASAV, {"show bgp neighbors": idle}, monkeypatch)
    assert health.check_bgp_established(node) is False


@pytest.mark.parametrize("profile", [CISCO_XRV, CISCO_XRV9K, CISCO_ASAV])
def test_ospf_isis_not_checked(profile: VendorProfile, monkeypatch) -> None:
    # No Junos commands are sent to these devices.
    node = _node(profile, {}, monkeypatch)
    assert health.check_ospf_full(node) is None
    assert health.check_isis_up(node) is None
    assert health.check_platform_warnings(node) == []
