import pytest

from lab_validation.parsers.sonic.commands.interfaces import (
    parse_show_interfaces_status,
    parse_show_ip_interfaces,
)
from lab_validation.parsers.sonic.models.interfaces import (
    SonicInterfaceStatus,
    SonicIpInterface,
)

# Real output from a containerlab sonic-vm node (SONiC.202605), first and
# last rows.
SHOW_INTERFACES_STATUS = """\
  Interface            Lanes    Speed    MTU    FEC           Alias    Vlan    Oper    Admin    Type    Asym PFC
-----------  ---------------  -------  -----  -----  --------------  ------  ------  -------  ------  ----------
  Ethernet0      25,26,27,28      40G   9100    N/A    fortyGigE0/0  routed      up       up     N/A         N/A
Ethernet124     97,98,99,100      40G   9100    N/A  fortyGigE0/124  routed    down       up     N/A         N/A
"""  # noqa: E501


def test_parse_show_interfaces_status() -> None:
    assert parse_show_interfaces_status(SHOW_INTERFACES_STATUS) == [
        SonicInterfaceStatus(
            name="Ethernet0", speed=40e9, mtu=9100, oper_up=True, admin_up=True
        ),
        SonicInterfaceStatus(
            name="Ethernet124", speed=40e9, mtu=9100, oper_up=False, admin_up=True
        ),
    ]


def test_parse_show_interfaces_status_megabit_speed() -> None:
    text = SHOW_INTERFACES_STATUS.replace("40G   9100", "100M   9100", 1)
    assert parse_show_interfaces_status(text)[0].speed == 100e6


def test_parse_show_interfaces_status_rejects_unknown_state() -> None:
    text = SHOW_INTERFACES_STATUS.replace("up       up", "up  unknown", 1)
    with pytest.raises(AssertionError):
        parse_show_interfaces_status(text)


# Real output from a containerlab sonic-vm node (SONiC.202605), trimmed.
SHOW_IP_INTERFACES = """\
Interface    Master    IPv4 address/mask    Admin/Oper    BGP Neighbor    Neighbor IP
-----------  --------  -------------------  ------------  --------------  -------------
Ethernet0    Vrf1      192.168.12.0/31      up/up         N/A             N/A
Ethernet4              192.168.12.2/31      up/up         N/A             N/A
"""

# SONiC 3.1.2 Enterprise has 'Master' after the address, and a 'Flags' column.
SHOW_IP_INTERFACES_ENTERPRISE = """\
Interface    IPv4 address/mask    Master    Admin/Oper    BGP Neighbor    Neighbor IP    Flags
-----------  -------------------  --------  ------------  --------------  -------------  -------
Ethernet0    10.1.23.1/30                   up/up         N/A             N/A
Ethernet1    10.1.21.1/30         Vrf1      up/up         N/A             N/A
"""  # noqa: E501

# show_ipv4_intf_with_multple_ips in sonic-net/sonic-utilities
# tests/show_ip_int_test.py, branch 202605.
SHOW_IP_INTERFACES_MULTIPLE = """\
Interface        Master    IPv4 address/mask    Admin/Oper    BGP Neighbor    Neighbor IP
---------------  --------  -------------------  ------------  --------------  -------------
Ethernet0                  20.1.1.1/24          error/down    T2-Peer         20.1.1.5
                           21.1.1.1/24                        N/A             N/A
"""  # noqa: E501


def test_parse_show_ip_interfaces() -> None:
    assert parse_show_ip_interfaces(SHOW_IP_INTERFACES) == [
        SonicIpInterface(name="Ethernet0", vrf="Vrf1", prefixes=["192.168.12.0/31"]),
        SonicIpInterface(name="Ethernet4", vrf="default", prefixes=["192.168.12.2/31"]),
    ]


def test_parse_show_ip_interfaces_master_after_address() -> None:
    assert parse_show_ip_interfaces(SHOW_IP_INTERFACES_ENTERPRISE) == [
        SonicIpInterface(name="Ethernet0", vrf="default", prefixes=["10.1.23.1/30"]),
        SonicIpInterface(name="Ethernet1", vrf="Vrf1", prefixes=["10.1.21.1/30"]),
    ]


def test_parse_show_ip_interfaces_multiple_addresses() -> None:
    assert parse_show_ip_interfaces(SHOW_IP_INTERFACES_MULTIPLE) == [
        SonicIpInterface(
            name="Ethernet0",
            vrf="default",
            prefixes=["20.1.1.1/24", "21.1.1.1/24"],
        )
    ]
