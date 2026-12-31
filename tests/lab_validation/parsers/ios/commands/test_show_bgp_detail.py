from pathlib import Path

import pytest

from lab_validation.parsers.ios.commands.show_bgp_detail import parse_show_bgp_detail

_SNAPSHOTS = Path(__file__).parents[5] / "snapshots"

# The multipath paths, the Originator line, and the community lines follow IOS
# documentation and the one-prefix command; no lab has collected them.
_OUTPUT = """\
For address family: IPv4 Unicast

BGP routing table entry for 10.0.0.0/24, version 2
  Paths: (3 available, best #1, table default)
  Multipath: iBGP
  Advertised to update-groups:
     1
  Refresh Epoch 1
  65001 65002
    10.0.12.2 (metric 2) from 10.0.12.3 (3.3.3.3)
      Origin IGP, metric 5, localpref 200, valid, internal, multipath, best
      Community: 4259971172 no-export 1:1 1:2 1:3 1:4 1:5 1:6 1:7 1:8
        local-AS
      Originator: 2.2.2.2, Cluster list: 3.3.3.3
      rx pathid: 0, tx pathid: 0x0
  Refresh Epoch 1
  65001 65002
    10.0.13.2 from 10.0.13.2 (4.4.4.4)
      Origin IGP, localpref 200, valid, internal, multipath(oldest)
      rx pathid: 0, tx pathid: 0
  Refresh Epoch 1
  65001 65002, (received-only)
    10.0.14.2 from 10.0.14.2 (5.5.5.5)
      Origin EGP, localpref 100, valid, external
      rx pathid: 0, tx pathid: 0

For address family: VPNv4 Unicast

Route Distinguisher: 65003:2 (default for vrf d2_ce)
BGP routing table entry for 65003:2:192.168.123.4/32, version 17
  Paths: (1 available, best #1, table d2_ce)
  Not advertised to any peer
  Refresh Epoch 1
  65004, imported path from 65003:4:192.168.123.4/32 (d4_shared)
    10.34.31.2 (via vrf d4_shared) (via d4_shared) from 10.34.31.2 (192.168.123.4)
      Origin incomplete, metric 0, localpref 100, weight 32768, valid, external, best
      Extended Community: RT:65003:44
      rx pathid: 0, tx pathid: 0x0
Route Distinguisher: 65003:9
BGP routing table entry for 65003:9:9.9.9.9/32, version 3
  Paths: (1 available, best #1, no table)
  Not advertised to any peer
  Refresh Epoch 1
  Local
    10.0.0.9 (inaccessible) from 10.0.0.9 (9.9.9.9)
      Origin IGP, localpref 100, valid, internal, best
      rx pathid: 0, tx pathid: 0x0

For address family: L2VPN E-VPN

Route Distinguisher: 65003:9
BGP routing table entry for [3][65003:9][0][32][9.9.9.9]/17, version 4
  Paths: (1 available, best #1, table evi_1)
"""


def test_parse_show_bgp_detail() -> None:
    paths = parse_show_bgp_detail(_OUTPUT)

    assert [(p.address_family, p.vrf, p.prefix) for p in paths] == [
        ("IPv4 Unicast", "default", "10.0.0.0/24"),
        ("IPv4 Unicast", "default", "10.0.0.0/24"),
        ("IPv4 Unicast", "default", "10.0.0.0/24"),
        ("VPNv4 Unicast", "d2_ce", "65003:2:192.168.123.4/32"),
        ("VPNv4 Unicast", "default", "65003:9:9.9.9.9/32"),
    ]
    reflected, second, received_only, imported, local = paths

    assert reflected.as_path == "65001 65002"
    assert reflected.next_hop == "10.0.12.2"
    assert reflected.peer == "10.0.12.3"
    assert reflected.router_id == "3.3.3.3"
    assert reflected.originator == "2.2.2.2"
    assert reflected.metric == 5
    assert reflected.local_preference == 200
    assert reflected.weight is None
    assert reflected.communities == (
        "4259971172",
        "no-export",
        *(f"1:{i}" for i in range(1, 9)),
        "local-AS",
    )
    assert (reflected.best, reflected.multipath) == (True, True)
    assert (second.best, second.multipath) == (False, True)
    assert second.metric is None
    assert second.originator is None
    assert second.communities == ()
    assert (received_only.best, received_only.multipath) == (False, False)
    assert received_only.origin == "egp"

    assert imported.imported
    assert imported.as_path == "65004"
    assert imported.weight == 32768
    assert imported.origin == "incomplete"
    assert local.as_path == ""
    assert not local.imported


@pytest.mark.parametrize("output", ["% BGP not active\n", "% Network not in table\n"])
def test_parse_show_bgp_detail_no_entry(output: str) -> None:
    assert parse_show_bgp_detail(output) == []


def test_parse_show_bgp_detail_unread_path() -> None:
    output = """\
BGP routing table entry for 10.0.0.0/24, version 2
  Paths: (1 available, best #1, table default)
"""
    with pytest.raises(ValueError, match="1 paths available, read 0"):
        parse_show_bgp_detail(output)


def test_parse_show_bgp_detail_one_prefix() -> None:
    # "show ip bgp <prefix>" does not indent the Paths line.
    output = """\
BGP routing table entry for 192.0.2.0/24, version 2
Paths: (1 available, best #1, table default)
  Not advertised to any peer
  Refresh Epoch 1
  64512
    10.0.1.1 from 10.0.1.1 (10.0.1.1)
      Origin IGP, metric 0, localpref 200, valid, external, best
      rx pathid: 0, tx pathid: 0x0
      Updated on Dec 31 2026 22:26:40 UTC
"""
    [path] = parse_show_bgp_detail(output)
    assert path.prefix == "192.0.2.0/24"
    assert path.as_path == "64512"
    assert path.next_hop == "10.0.1.1"
    assert path.local_preference == 200
    assert path.best


def test_parse_show_bgp_detail_no_path_count() -> None:
    output = """\
BGP routing table entry for 10.0.0.0/24, version 2
  Not advertised to any peer
"""
    with pytest.raises(ValueError, match="10.0.0.0/24: no Paths line"):
        parse_show_bgp_detail(output)


@pytest.mark.parametrize("hostname,count", [("d3_pe", 13), ("d4_shared", 6)])
def test_parse_show_bgp_detail_collected(hostname: str, count: int) -> None:
    path = (
        _SNAPSHOTS
        / "iosxe_vrf_route_leaking_wide_eigrp/show"
        / hostname
        / "show_ip_bgp_all_detail.txt"
    )
    paths = parse_show_bgp_detail(path.read_text())
    assert len([p for p in paths if p.best]) == count
