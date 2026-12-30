import pytest

from lab_validation.parsers.ios.commands.ospf import (
    IosOspfNeighbor,
    parse_show_ip_ospf_neighbor,
)


def test_parse_show_ip_ospf_neighbor() -> None:
    text = """
Neighbor ID     Pri   State           Dead Time   Address         Interface
10.0.0.2          1   FULL/DR         00:00:33    10.12.12.2      GigabitEthernet2
10.0.0.3          0   FULL/  -        00:00:39    10.13.13.3      Tunnel1
10.0.0.4          1   2WAY/DROTHER    00:00:31    10.12.12.4      Vlan10
10.0.0.5          1   DOWN/DROTHER       -        10.12.12.5      Port-channel23
"""
    neighbors = parse_show_ip_ospf_neighbor(text)

    assert neighbors[0] == IosOspfNeighbor(
        neighbor_id="10.0.0.2",
        state="FULL",
        role="DR",
        address="10.12.12.2",
        interface="GigabitEthernet2",
    )
    assert [(n.state, n.role, n.interface) for n in neighbors[1:]] == [
        ("FULL", "-", "Tunnel1"),
        ("2WAY", "DROTHER", "Vlan10"),
        ("DOWN", "DROTHER", "Port-channel23"),
    ]


def test_parse_show_ip_ospf_neighbor_empty() -> None:
    assert parse_show_ip_ospf_neighbor("\n") == []


def test_parse_show_ip_ospf_neighbor_unexpected_line() -> None:
    with pytest.raises(AssertionError, match="Unexpected line"):
        parse_show_ip_ospf_neighbor("% Invalid input detected at '^' marker.")
