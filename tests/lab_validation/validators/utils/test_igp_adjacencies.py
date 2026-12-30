from pathlib import Path

from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.IosValidator import IosValidator
from lab_validation.validators.NxosValidator import NxosValidator

_OSPF_TITLES = (
    "Neighbor ID     Pri   State           Dead Time   Address         Interface\n"
)


def _ospf(state: str, address: str, interface: str = "GigabitEthernet2") -> str:
    return f"10.0.0.2  1  {state}  00:00:33  {address}  {interface}\n"


def _eigrp(address: str, interface: str, vrf: str = "") -> str:
    header = "EIGRP-IPv4 Neighbors for AS(1)" + (f" VRF({vrf})" if vrf else "")
    return f"{header}\n0  {address}  {interface}  10 17:17:49  1  100  0  14\n"


def _edge(
    address: str,
    interface: str = "GigabitEthernet2",
    protocol: str = "OSPF",
    vrf: str = "default",
) -> IgpAdjacency:
    return IgpAdjacency(
        protocol=protocol, vrf=vrf, interface=interface, neighbor_ips=(address,)
    )


def test_ios_without_neighbor_data(tmp_path: Path) -> None:
    validator = IosValidator(tmp_path)

    assert validator.validate_igp_adjacencies([_edge("10.0.0.2")]) is None


def test_ios_ospf_states(tmp_path: Path) -> None:
    (tmp_path / "show_ip_ospf_neighbor.txt").write_text(
        _OSPF_TITLES
        + _ospf("FULL/DR", "10.0.0.2")
        + _ospf("FULL/BDR", "10.0.0.3")
        + _ospf("DOWN/DROTHER", "10.0.0.4")
        + _ospf("EXSTART/DR", "10.0.0.5")
        + _ospf("2WAY/DROTHER", "10.0.0.6")
        + _ospf("2WAY/DROTHER", "10.0.0.7")
    )
    validator = IosValidator(tmp_path)

    failures = validator.validate_igp_adjacencies(
        [
            _edge("10.0.0.2"),
            _edge("10.0.0.4"),
            _edge("10.0.0.6"),
            _edge("10.0.0.8"),
            # EIGRP was not collected, so it is not compared.
            _edge("10.0.0.9", protocol="EIGRP"),
        ]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.3 on gigabitethernet2": (
            "on the device only (state FULL/BDR)"
        ),
        "OSPF neighbor 10.0.0.4 on gigabitethernet2": (
            "in Batfish only (the device has it in state DOWN/DROTHER)"
        ),
        "OSPF neighbor 10.0.0.8 on gigabitethernet2": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_ios_ospf_interface_must_match(tmp_path: Path) -> None:
    (tmp_path / "show_ip_ospf_neighbor.txt").write_text(
        _OSPF_TITLES + _ospf("FULL/DR", "10.0.0.2")
    )

    failures = IosValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", interface="GigabitEthernet3")]
    )

    assert failures is not None
    assert sorted(failures) == [
        "OSPF neighbor 10.0.0.2 on gigabitethernet2",
        "OSPF neighbor 10.0.0.2 on gigabitethernet3",
    ]


def test_ios_leaves_out_management(tmp_path: Path) -> None:
    (tmp_path / "show_vrf.txt").write_text(
        "  Name                             Default_RD            Protocols   Interfaces\n"
        "  clab-mgmt                        <not set>             ipv4        Gi1\n"
    )
    (tmp_path / "show_ip_ospf_neighbor.txt").write_text(
        _OSPF_TITLES + _ospf("FULL/DR", "10.0.0.2", "GigabitEthernet1")
    )

    failures = IosValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.3", interface="GigabitEthernet1", vrf="clab-mgmt")]
    )

    assert failures == {}


def test_ios_eigrp_compares_collected_vrfs(tmp_path: Path) -> None:
    (tmp_path / "show_ip_eigrp_neighbors.txt").write_text(_eigrp("10.0.0.2", "Gi1"))
    # An older lab's file name, and the lab builder's.
    (tmp_path / "show_ip_eigrp_vrf_red.txt").write_text(
        _eigrp("10.1.0.2", "Gi2", "red")
    )
    (tmp_path / "show_ip_eigrp_vrf_blue_neighbors.txt").write_text("")

    failures = IosValidator(tmp_path).validate_igp_adjacencies(
        [
            _edge("10.0.0.2", "GigabitEthernet1", "EIGRP"),
            _edge("10.2.0.2", "GigabitEthernet3", "EIGRP", vrf="blue"),
            _edge("10.3.0.2", "GigabitEthernet4", "EIGRP", vrf="green"),
            # OSPF was not collected, so it is not compared.
            _edge("10.4.0.2"),
        ]
    )

    assert failures == {
        "EIGRP neighbor 10.1.0.2 on gigabitethernet2": (
            "on the device only (state listed)"
        ),
        "EIGRP neighbor 10.2.0.2 on gigabitethernet3": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_nxos_eigrp(tmp_path: Path) -> None:
    validator = NxosValidator(tmp_path)
    assert validator.validate_igp_adjacencies([]) is None
    (tmp_path / "show_ip_eigrp_neighbors_detail_vrf_all.txt").write_text(
        "IP-EIGRP neighbors for process 1 VRF default\n"
        "0   10.0.0.2   Eth1/1   14   02:03:28  1    50    0   14\n"
        "IP-EIGRP neighbors for process 1 VRF management\n"
        "0   10.9.0.2   mgmt0    14   02:03:28  1    50    0   14\n"
    )

    failures = validator.validate_igp_adjacencies(
        [
            _edge("10.0.0.3", "Ethernet1/2", "EIGRP"),
            # NX-OS OSPF is not compared.
            _edge("10.0.0.4", "Ethernet1/3"),
        ]
    )

    assert failures == {
        "EIGRP neighbor 10.0.0.2 on ethernet1/1": "on the device only (state listed)",
        "EIGRP neighbor 10.0.0.3 on ethernet1/2": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_nxos_eigrp_feature_disabled(tmp_path: Path) -> None:
    (tmp_path / "show_ip_eigrp_neighbors_detail_vrf_all.txt").write_text(
        "                         ^\n% Invalid command at '^' marker.\n"
    )

    assert NxosValidator(tmp_path).validate_igp_adjacencies([]) == {}
