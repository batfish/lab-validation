import pytest

from lab_validation.parsers.nxos.commands.eigrp import (
    NxosEigrpNeighbor,
    parse_show_ip_eigrp_neighbors_detail,
)


def test_parse_show_ip_eigrp_neighbors_detail() -> None:
    text = """\
IP-EIGRP neighbors for process 1 VRF default
H   Address                 Interface       Hold  Uptime  SRTT   RTO  Q  Seq
                                            (sec)         (ms)       Cnt Num
0   10.12.11.2              Eth1/1          14   02:03:28  1    50    0   14
   Restart time 01:29:36
   Version 8.0/1.2, Retrans: 1, Retries: 0, BFD state: N/A, Prefixes: 2
IP-EIGRP neighbors for process 45 VRF red
H   Address                 Interface       Hold  Uptime  SRTT   RTO  Q  Seq
                                            (sec)         (ms)       Cnt Num
0   10.12.45.2              Po45.10         11   02:03:26  7    50    0   4
"""

    assert parse_show_ip_eigrp_neighbors_detail(text) == [
        NxosEigrpNeighbor(vrf="default", address="10.12.11.2", interface="Ethernet1/1"),
        NxosEigrpNeighbor(
            vrf="red", address="10.12.45.2", interface="Port-channel45.10"
        ),
    ]


def test_parse_unexpected_line() -> None:
    with pytest.raises(AssertionError, match="Unexpected line"):
        parse_show_ip_eigrp_neighbors_detail("EIGRP is not running")
