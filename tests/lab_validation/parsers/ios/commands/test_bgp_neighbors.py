from lab_validation.parsers.ios.commands.bgp_neighbors import (
    IosBgpNeighbor,
    parse_show_ip_bgp_all_neighbor,
)


def test_parse_neighbors_of_vrfs_and_address_families() -> None:
    text = """\
For address family: IPv4 Unicast
BGP neighbor is 10.0.12.2,  remote AS 65002, external link
  BGP version 4, remote router ID 2.2.2.2
  BGP state = Established, up for 00:07:04
For address family: VPNv4 Unicast
BGP neighbor is 10.0.12.2,  vrf TRUSTED,  remote AS 65003, external link
  BGP state = Idle
BGP neighbor is *10.0.13.2,  remote AS 65003, external link
  BGP state = Active
"""
    assert parse_show_ip_bgp_all_neighbor(text) == [
        IosBgpNeighbor(vrf="default", neighbor="10.0.12.2", state="Established"),
        IosBgpNeighbor(vrf="TRUSTED", neighbor="10.0.12.2", state="Idle"),
        IosBgpNeighbor(vrf="default", neighbor="10.0.13.2", state="Active"),
    ]


def test_parse_bgp_not_active() -> None:
    assert parse_show_ip_bgp_all_neighbor("% BGP not active\n") == []
