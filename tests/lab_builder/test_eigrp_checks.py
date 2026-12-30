"""Tests for the EIGRP neighbor check on Cisco IOS-XE and NX-OS.

The neighbor tables are rows of show output in the
iosxe_vrf_route_leaking_classic_eigrp, iosxe_eigrp_multi_process, and
nxos_eigrp_neighbor snapshots. Tables of a VRF other than default are those
rows under a header edited to name the VRF.
"""

from __future__ import annotations

import pytest

from lab_builder import validate
from lab_builder.config import (
    CISCO_CSR1000V,
    CISCO_N9KV,
    VJUNOS_ROUTER,
    VendorProfile,
)
from lab_builder.models import NodeInfo

IOSXE_NEIGHBORS = """\
EIGRP-IPv4 Neighbors for AS(1)
H   Address                 Interface              Hold Uptime   SRTT   RTO  Q  Seq
                                                   (sec)         (ms)       Cnt Num
0   10.12.11.2              Gi1                      10 17:17:49    1   100  0  14
EIGRP-IPv4 Neighbors for AS(23)
H   Address                 Interface              Hold Uptime   SRTT   RTO  Q  Seq
                                                   (sec)         (ms)       Cnt Num
0   10.12.23.2              Po23                     10 16:47:12    1   100  0  6
EIGRP-IPv4 Neighbors for AS(3)
"""

IOSXE_NAMED_MODE_NEIGHBORS = """\
EIGRP-IPv4 VR(dcborder) Address-Family Neighbors for AS(103)
H   Address                 Interface              Hold Uptime   SRTT   RTO  Q  Seq
                                                   (sec)         (ms)       Cnt Num
0   33.33.33.1              Gi3                      11 02:15:34    1   100  0  17
"""

NXOS_NEIGHBORS = """\
IP-EIGRP neighbors for process 1 VRF default
H   Address                 Interface       Hold  Uptime  SRTT   RTO  Q  Seq
                                            (sec)         (ms)       Cnt Num
0   10.12.11.2              Eth1/1          14   02:03:28  1    50    0   14
IP-EIGRP neighbors for process 45 VRF blue
H   Address                 Interface       Hold  Uptime  SRTT   RTO  Q  Seq
                                            (sec)         (ms)       Cnt Num
0   10.12.45.2              Po45.10         11   02:03:26  7    50    0   4
"""


def _check(
    monkeypatch: pytest.MonkeyPatch,
    profile: VendorProfile,
    outputs: dict[str, str],
    **spec: str,
) -> validate.CheckResult:
    monkeypatch.setattr(validate, "run_command", lambda node, cmd: outputs[cmd])
    node = NodeInfo(
        name="r1",
        kind=profile.containerlab_kind,
        profile=profile,
        management_ip="172.20.20.2",
    )
    [result] = validate.run_checks(
        [node], [{"type": "eigrp_neighbor_up", "node": "r1", **spec}]
    )
    return result


@pytest.mark.parametrize(
    "output,neighbor,passed",
    [
        (IOSXE_NEIGHBORS, "10.12.11.2", True),
        (IOSXE_NEIGHBORS, "10.12.23.2", True),
        # A prefix of a listed address.
        (IOSXE_NEIGHBORS, "10.12.23.", False),
        (IOSXE_NEIGHBORS, "10.12.11.3", False),
        (IOSXE_NAMED_MODE_NEIGHBORS, "33.33.33.1", True),
        ("", "10.12.11.2", False),
    ],
)
def test_iosxe(
    monkeypatch: pytest.MonkeyPatch, output: str, neighbor: str, passed: bool
) -> None:
    result = _check(
        monkeypatch,
        CISCO_CSR1000V,
        {"show ip eigrp neighbors": output},
        neighbor=neighbor,
    )
    assert result.passed == passed, result.detail


def test_iosxe_vrf(monkeypatch: pytest.MonkeyPatch) -> None:
    output = IOSXE_NEIGHBORS.replace("AS(1)", "AS(1) VRF(blue)")
    result = _check(
        monkeypatch,
        CISCO_CSR1000V,
        {"show ip eigrp vrf blue neighbors": output},
        neighbor="10.12.11.2",
        vrf="blue",
    )
    assert result.passed, result.detail


@pytest.mark.parametrize(
    "neighbor,vrf,passed",
    [
        ("10.12.11.2", "default", True),
        ("10.12.11.2", "blue", False),
        ("10.12.45.2", "blue", True),
        ("10.12.45.2", "default", False),
    ],
)
def test_nxos_vrf(
    monkeypatch: pytest.MonkeyPatch, neighbor: str, vrf: str, passed: bool
) -> None:
    result = _check(
        monkeypatch,
        CISCO_N9KV,
        {"show ip eigrp neighbors vrf all": NXOS_NEIGHBORS},
        neighbor=neighbor,
        vrf=vrf,
    )
    assert result.passed == passed, result.detail


def test_nxos_vrf_defaults_to_default(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _check(
        monkeypatch,
        CISCO_N9KV,
        {"show ip eigrp neighbors vrf all": NXOS_NEIGHBORS},
        neighbor="10.12.45.2",
    )
    assert not result.passed, result.detail


def test_command_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _check(monkeypatch, CISCO_CSR1000V, {}, neighbor="10.12.11.2")
    assert not result.passed
    assert result.detail.startswith("command failed")


def test_other_vendor(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _check(monkeypatch, VJUNOS_ROUTER, {}, neighbor="10.12.11.2")
    assert not result.passed
    assert "not implemented" in result.detail


def test_iosxe_collects_eigrp_state() -> None:
    assert {
        "show ip eigrp neighbors",
        "show ip eigrp topology",
        "show ip protocols",
    } <= set(CISCO_CSR1000V.show_commands)
