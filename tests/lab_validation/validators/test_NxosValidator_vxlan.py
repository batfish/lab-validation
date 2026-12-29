from pathlib import Path

from lab_validation.validators.batfish_models.vxlan import VxlanVniProperties
from lab_validation.validators.NxosValidator import NxosValidator


def _vni(
    vni: int, flood: set[str] | None, mcast: str | None = None
) -> VxlanVniProperties:
    return VxlanVniProperties(
        node="nx1",
        vrf="default",
        vni=vni,
        vlan=10,
        local_vtep_ip="1.1.1.1",
        multicast_group=mcast,
        vtep_flood_list=None if flood is None else frozenset(flood),
    )


def test_matching_flood_lists() -> None:
    assert (
        NxosValidator._validate_vxlan_vni_properties(
            {5010: frozenset({"2.2.2.2"}), 5020: frozenset()},
            [_vni(5010, {"2.2.2.2"}), _vni(5020, set()), _vni(5030, set())],
        )
        == {}
    )


def test_flood_list_differences() -> None:
    assert NxosValidator._validate_vxlan_vni_properties(
        {5010: frozenset({"192.0.2.99"}), 5020: frozenset(), 5040: frozenset()},
        [
            _vni(5010, {"192.0.2.99", "2.2.2.2"}),
            _vni(5020, None, mcast="239.1.1.1"),
            _vni(5030, {"2.2.2.2"}),
        ],
    ) == {
        5010: {"device": ["192.0.2.99"], "batfish": ["192.0.2.99", "2.2.2.2"]},
        5020: {"device": [], "batfish": "multicast group 239.1.1.1"},
        5030: {"device": "no ingress replication", "batfish": ["2.2.2.2"]},
        5040: "VNI missing in Batfish",
    }


def test_no_device_data(tmp_path: Path) -> None:
    device = tmp_path / "show" / "nx1"
    device.mkdir(parents=True)
    assert NxosValidator(device).validate_vxlan_vni_properties([]) is None


_SHOW_NVE_VNI = """\
Interface VNI      Multicast-group   State Mode Type [BD/VRF]      Flags
--------- -------- ----------------- ----- ---- ------------------ -----
nve1      10010    239.1.1.10        Up    CP   L2 [10]
nve1      10020    UnicastBGP        Up    CP   L2 [20]
nve1      10030    239.1.1.30        Down  CP   L2 [30]
nve1      50999    n/a               Up    CP   L3 [TENANT]
"""


def _l2(vni: int, vlan: int, mcast: str | None) -> VxlanVniProperties:
    return VxlanVniProperties(
        node="nx1",
        vrf="default",
        vni=vni,
        vlan=vlan,
        local_vtep_ip="1.1.1.1",
        multicast_group=mcast,
        vtep_flood_list=None if mcast else frozenset(),
    )


def _device(tmp_path: Path, text: str) -> NxosValidator:
    device = tmp_path / "show" / "nx1"
    device.mkdir(parents=True)
    (device / "show_nve_vni.txt").write_text(text)
    return NxosValidator(device)


def test_l2_vnis_match(tmp_path: Path) -> None:
    validator = _device(tmp_path, _SHOW_NVE_VNI)
    assert (
        validator.validate_vxlan_vni_properties(
            [_l2(10010, 10, "239.1.1.10"), _l2(10020, 20, None)]
        )
        == {}
    )


def test_l2_vni_differences(tmp_path: Path) -> None:
    validator = _device(tmp_path, _SHOW_NVE_VNI)
    assert validator.validate_vxlan_vni_properties(
        [_l2(10020, 21, "239.1.1.20"), _l2(10030, 30, "239.1.1.30")]
    ) == {
        10010: "VNI missing in Batfish",
        10020: {
            "vlan": {"device": "20", "batfish": 21},
            "multicast_group": {"device": "UnicastBGP", "batfish": "239.1.1.20"},
        },
        10030: {"device": "L2 Down", "batfish": "L2 VNI"},
    }


def test_l3_vnis(tmp_path: Path) -> None:
    validator = _device(tmp_path, _SHOW_NVE_VNI)
    assert validator.validate_vxlan_l3_vnis([_l2(10010, 10, "239.1.1.10")]) == {
        50999: {"device": "L3 VNI of VRF TENANT", "batfish": "VNI missing in Batfish"}
    }
    l3 = VxlanVniProperties(
        node="nx1",
        vrf="TENANT",
        vni=50999,
        vlan=None,
        local_vtep_ip="1.1.1.1",
        multicast_group=None,
        vtep_flood_list=None,
    )
    assert validator.validate_vxlan_l3_vnis([l3]) == {}


def test_l3_vnis_none_up(tmp_path: Path) -> None:
    validator = _device(
        tmp_path, _SHOW_NVE_VNI.replace("Up    CP   L3", "Down  CP   L3")
    )
    assert validator.validate_vxlan_l3_vnis([]) is None
