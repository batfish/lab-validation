import json
from pathlib import Path

from lab_validation.validators.AristaValidator import AristaValidator
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.IosValidator import IosValidator
from lab_validation.validators.JunosValidator import JunosValidator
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


def test_ios_ospf_two_way_without_a_full_neighbor(tmp_path: Path) -> None:
    """A segment with a Full neighbor has a DR; one without has none."""
    (tmp_path / "show_ip_ospf_neighbor.txt").write_text(
        _OSPF_TITLES
        + _ospf("2WAY/DROTHER", "10.0.0.2")
        + _ospf("FULL/BDR", "10.0.1.2", "GigabitEthernet3")
        + _ospf("2WAY/DROTHER", "10.0.1.3", "GigabitEthernet3")
    )

    failures = IosValidator(tmp_path).validate_igp_adjacencies(
        [
            _edge("10.0.0.2"),
            _edge("10.0.1.2", "GigabitEthernet3"),
            _edge("10.0.1.3", "GigabitEthernet3"),
        ]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on gigabitethernet2": (
            "in Batfish only (the device has it in state 2WAY/DROTHER)"
        ),
    }


def _write_junos_ospf(tmp_path: Path, *neighbors: tuple[str, str, str]) -> None:
    listed = [
        {
            "neighbor-address": [{"data": address}],
            "interface-name": [{"data": interface}],
            "ospf-neighbor-state": [{"data": state}],
        }
        for address, interface, state in neighbors
    ]
    (tmp_path / "show_ospf_neighbor_|_display_json.txt").write_text(
        json.dumps({"ospf-neighbor-information": [{"ospf-neighbor": listed}]})
    )


def test_junos_without_neighbor_data(tmp_path: Path) -> None:
    validator = JunosValidator(tmp_path)

    assert validator.validate_igp_adjacencies([_edge("10.0.0.2")]) is None


def test_junos_ospf_states(tmp_path: Path) -> None:
    _write_junos_ospf(
        tmp_path,
        ("10.0.0.2", "ge-0/0/0.0", "2Way"),
        ("10.0.1.2", "ge-0/0/1.0", "Full"),
        ("10.0.1.3", "ge-0/0/1.0", "2Way"),
        ("10.0.2.2", "ge-0/0/2.0", "Full"),
        ("10.0.3.2", "ge-0/0/3.0", "ExStart"),
    )

    failures = JunosValidator(tmp_path).validate_igp_adjacencies(
        [
            _edge("10.0.0.2", "ge-0/0/0.0"),
            _edge("10.0.1.2", "ge-0/0/1.0"),
            _edge("10.0.1.3", "ge-0/0/1.0"),
            _edge("10.0.3.2", "ge-0/0/3.0"),
            # "show ospf neighbor" lists the master instance only.
            _edge("10.0.4.2", "ge-0/0/4.0", vrf="VR"),
            _edge("10.0.5.2", "ge-0/0/5.0", "EIGRP"),
        ]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on ge-0/0/0.0": (
            "in Batfish only (the device has it in state 2Way)"
        ),
        "OSPF neighbor 10.0.2.2 on ge-0/0/2.0": "on the device only (state Full)",
        "OSPF neighbor 10.0.3.2 on ge-0/0/3.0": (
            "in Batfish only (the device has it in state ExStart)"
        ),
    }


def test_junos_ospf_not_running(tmp_path: Path) -> None:
    (tmp_path / "show_ospf_neighbor_|_display_json.txt").write_text(
        '{"output": [{"data": "OSPF instance is not running"}]}'
    )

    failures = JunosValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", "ge-0/0/0.0")]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on ge-0/0/0.0": (
            "in Batfish only (the device does not list it)"
        ),
    }


def _write_junos_routes(tmp_path: Path, *routes: tuple[str, str, str, str]) -> None:
    """Writes (table, prefix, protocol, interface) routes."""
    tables = [
        {
            "table-name": [{"data": table}],
            "rt": [
                {
                    "rt-destination": [{"data": prefix}],
                    "rt-entry": [
                        {
                            "active-tag": [{"data": "*"}],
                            "protocol-name": [{"data": protocol}],
                            "preference": [{"data": "10"}],
                            "nh": [{"via": [{"data": interface}]}],
                        }
                    ],
                }
            ],
        }
        for table, prefix, protocol, interface in routes
    ]
    (tmp_path / "show_route_|_display_json.txt").write_text(
        json.dumps({"route-information": [{"route-table": tables}]})
    )


def test_junos_ospf3_ipv4_realm(tmp_path: Path) -> None:
    """Batfish's OSPF edges of the realm are not in "show ospf neighbor"."""
    (tmp_path / "show_ospf_neighbor_|_display_json.txt").write_text(
        '{"output": [{"data": "OSPF instance is not running"}]}'
    )
    _write_junos_routes(
        tmp_path,
        ("inet.0", "10.255.0.2/32", "OSPF3", "ge-0/0/0.0"),
        ("inet6.0", "2001:db8::/64", "OSPF3", "ge-0/0/1.0"),
    )

    failures = JunosValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", "ge-0/0/0.0"), _edge("10.0.1.2", "ge-0/0/1.0")]
    )

    assert failures == {
        "OSPF neighbor 10.0.1.2 on ge-0/0/1.0": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_junos_ospf_neighbor_beside_ipv4_realm(tmp_path: Path) -> None:
    """An interface with OSPFv2 neighbors is compared."""
    _write_junos_ospf(tmp_path, ("10.0.0.2", "ge-0/0/0.0", "2Way"))
    _write_junos_routes(tmp_path, ("inet.0", "10.255.0.2/32", "OSPF3", "ge-0/0/0.0"))

    failures = JunosValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", "ge-0/0/0.0")]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on ge-0/0/0.0": (
            "in Batfish only (the device has it in state 2Way)"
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


def _write_eos_ospf(
    tmp_path: Path,
    vrfs: dict[str, list[tuple[str, str, str]]],
    filename: str = "show_ip_ospf_neighbor_|_json.txt",
) -> None:
    """Writes (address, interface, state) neighbors by VRF."""
    (tmp_path / filename).write_text(
        json.dumps(
            {
                "vrfs": {
                    vrf: {
                        "instList": {
                            "1": {
                                "ospfNeighborEntries": [
                                    {
                                        "interfaceAddress": address,
                                        "interfaceName": interface,
                                        "adjacencyState": state,
                                    }
                                    for address, interface, state in neighbors
                                ]
                            }
                        }
                    }
                    for vrf, neighbors in vrfs.items()
                }
            }
        )
    )


def test_arista_without_neighbor_data(tmp_path: Path) -> None:
    validator = AristaValidator(tmp_path)

    assert validator.validate_igp_adjacencies([_edge("10.0.0.2")]) is None


def test_arista_ospf_states_in_every_vrf(tmp_path: Path) -> None:
    _write_eos_ospf(
        tmp_path,
        {
            "default": [
                ("10.0.0.2", "Ethernet1", "full"),
                ("10.0.1.2", "Ethernet2", "full"),
                ("10.0.1.3", "Ethernet2", "2Ways"),
                ("10.0.2.2", "Ethernet3", "2Ways"),
            ],
            "VR": [("10.1.0.2", "Ethernet4", "full")],
        },
    )

    failures = AristaValidator(tmp_path).validate_igp_adjacencies(
        [
            _edge("10.0.0.2", "Ethernet1"),
            _edge("10.0.1.2", "Ethernet2"),
            _edge("10.0.1.3", "Ethernet2"),
            _edge("10.0.2.2", "Ethernet3"),
            _edge("10.1.0.3", "Ethernet5", vrf="VR"),
            _edge("10.0.5.2", "Ethernet6", "EIGRP"),
        ]
    )

    assert failures == {
        "OSPF neighbor 10.0.2.2 on ethernet3": (
            "in Batfish only (the device has it in state 2Way)"
        ),
        "OSPF neighbor 10.1.0.2 on ethernet4": "on the device only (state full)",
        "OSPF neighbor 10.1.0.3 on ethernet5": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_arista_unnumbered_neighbors_with_one_address(tmp_path: Path) -> None:
    """Neighbors on unnumbered links can have one address on each."""
    _write_eos_ospf(
        tmp_path,
        {
            "default": [
                ("10.0.0.2", "Ethernet1", "full"),
                ("10.0.0.2", "Ethernet2", "full"),
            ]
        },
    )

    failures = AristaValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", "Ethernet1"), _edge("10.0.0.2", "Ethernet3")]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on ethernet2": "on the device only (state full)",
        "OSPF neighbor 10.0.0.2 on ethernet3": (
            "in Batfish only (the device does not list it)"
        ),
    }


def test_arista_ospf_not_running(tmp_path: Path) -> None:
    _write_eos_ospf(tmp_path, {}, "show_ip_ospf_neighbor_|_json.json")

    failures = AristaValidator(tmp_path).validate_igp_adjacencies(
        [_edge("10.0.0.2", "Ethernet1")]
    )

    assert failures == {
        "OSPF neighbor 10.0.0.2 on ethernet1": (
            "in Batfish only (the device does not list it)"
        ),
    }
