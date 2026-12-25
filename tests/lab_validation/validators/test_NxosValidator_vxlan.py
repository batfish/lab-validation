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
