import pytest

from lab_validation.parsers.ios.commands.eigrp import (
    IosEigrpNeighbor,
    parse_show_ip_eigrp_neighbors,
)

_TITLES = """\
H   Address                 Interface              Hold Uptime   SRTT   RTO  Q  Seq
                                                   (sec)         (ms)       Cnt Num
"""


@pytest.mark.parametrize(
    "header, vrf",
    [
        ("EIGRP-IPv4 Neighbors for AS(1)", "default"),
        ("EIGRP-IPv4 Neighbors for AS(100) VRF(vrf_100)", "vrf_100"),
        (
            "EIGRP-IPv4 VR(d1_ce) Address-Family Neighbors for AS(1)\n"
            "           VRF(d1_ce)",
            "d1_ce",
        ),
        ("EIGRP-IPv4 VR(dc) Address-Family Neighbors for AS(1)", "default"),
    ],
)
def test_parse_headers(header: str, vrf: str) -> None:
    text = (
        f"{header}\n{_TITLES}"
        "0   10.12.23.2              Po23                     10 16:47:12    1   100  0  6\n"
    )

    assert parse_show_ip_eigrp_neighbors(text) == [
        IosEigrpNeighbor(vrf=vrf, address="10.12.23.2", interface="Port-channel23")
    ]


def test_parse_several_processes() -> None:
    text = (
        f"EIGRP-IPv4 Neighbors for AS(1)\n{_TITLES}"
        "0   10.12.11.2              Gi1                      10 17:17:49    1   100  0  14\n"
        f"EIGRP-IPv4 Neighbors for AS(2) VRF(a)\n{_TITLES}"
        "0   10.12.12.2              Tu1                      10 17:17:49    1   100  0  14\n"
    )

    assert [(n.vrf, n.interface) for n in parse_show_ip_eigrp_neighbors(text)] == [
        ("default", "GigabitEthernet1"),
        ("a", "Tunnel1"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "%VRF Gi1 does not exist.\n",
        "EIGRP-IPv4 Neighbors for AS(1)\n% No usable Router-ID found\n",
    ],
)
def test_parse_no_neighbors(text: str) -> None:
    assert parse_show_ip_eigrp_neighbors(text) == []


def test_parse_unexpected_line() -> None:
    with pytest.raises(AssertionError, match="Unexpected line"):
        parse_show_ip_eigrp_neighbors("% Invalid input detected at '^' marker.")
