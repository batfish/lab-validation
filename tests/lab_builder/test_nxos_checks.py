"""Tests for Cisco NX-OS health and validation check parsing.

Fixtures are real ``show`` output captured from a running Cisco N9Kv
(NX-OS 10.3.9.M) while building the nxos_isis lab.
"""

from __future__ import annotations

import pytest

from lab_builder import health, validate
from lab_builder.config import CISCO_N9KV
from lab_builder.models import NodeInfo

# Real "show isis adjacency" with one established (UP) adjacency.
ISIS_ADJACENCY_UP = """\
IS-IS process: UNDERLAY VRF: default
IS-IS adjacency database:
Legend: '!': No AF level connectivity in given topology-subnet
System ID       SNPA            Level  State  Hold Time  Interface
r2              N/A             2      UP     00:00:29   Ethernet1/1
"""

# Same instance but the neighbor is still initializing.
ISIS_ADJACENCY_INIT = """\
IS-IS process: UNDERLAY VRF: default
IS-IS adjacency database:
System ID       SNPA            Level  State  Hold Time  Interface
r2              N/A             2      INIT   00:00:27   Ethernet1/1
"""

# No IS-IS instance configured / no adjacencies.
ISIS_NO_PROCESS = "% IS-IS is not enabled\n"

# "show ip route <prefix> vrf default" output for an IS-IS-learned loopback.
ROUTE_PRESENT = """\
IP Route Table for VRF "default"
'*' denotes best ucast next-hop
'**' denotes best mcast next-hop
'[x/y]' denotes [preference/metric]
'%<string>' in via output denotes VRF <string>

2.2.2.2/32, ubest/mbest: 1/0
    *via 10.0.0.1, Eth1/1, [115/40], 00:01:23, isis-UNDERLAY, L2
"""

ROUTE_ABSENT = """\
% Route not found
"""


# "show ip route 192.0.2.64/26 vrf default | json" for an iBGP route, captured
# while building the nxos_bgp_med_best_path lab.
ROUTE_JSON_IBGP = """\
{"TABLE_vrf": {"ROW_vrf": {"vrf-name-out": "default", "TABLE_addrf": {"ROW_addrf": {"addrf": "ipv4", "TABLE_prefix": {"ROW_prefix": {"ipprefix": "192.0.2.64/26", "ucast-nhops": "1", "mcast-nhops": "0", "attached": "false", "TABLE_path": {"ROW_path": {"ipnexthop": "10.0.12.1", "uptime": "PT1M14S", "pref": "200", "metric": "10", "clientname": "bgp-64500", "type": "internal", "tag": "64496", "ubest": "true"}}}}}}}}}
"""

# ROUTE_JSON_IBGP edited to a list of three paths: two best unicast paths and
# one that is not.
ROUTE_JSON_ECMP = """\
{"TABLE_vrf": {"ROW_vrf": {"vrf-name-out": "default", "TABLE_addrf": {"ROW_addrf": {"addrf": "ipv4", "TABLE_prefix": {"ROW_prefix": {"ipprefix": "192.0.2.64/26", "ucast-nhops": "2", "mcast-nhops": "0", "attached": "false", "TABLE_path": {"ROW_path": [{"ipnexthop": "10.0.12.1", "uptime": "PT1M14S", "pref": "200", "metric": "10", "clientname": "bgp-64500", "type": "internal", "tag": "64496", "ubest": "true"}, {"ipnexthop": "10.0.13.1", "uptime": "PT1M14S", "pref": "200", "metric": "10", "clientname": "bgp-64500", "type": "internal", "tag": "64496", "ubest": "true"}, {"ipnexthop": "10.0.14.1", "uptime": "PT1M14S", "pref": "200", "metric": "100", "clientname": "bgp-64500", "type": "internal", "tag": "64496", "ubest": "false"}]}}}}}}}}
"""

# ROUTE_JSON_IBGP with TABLE_path removed.
ROUTE_JSON_NO_PATHS = """\
{"TABLE_vrf": {"ROW_vrf": {"vrf-name-out": "default", "TABLE_addrf": {"ROW_addrf": {"addrf": "ipv4", "TABLE_prefix": {"ROW_prefix": {"ipprefix": "192.0.2.64/26", "ucast-nhops": "1", "mcast-nhops": "0", "attached": "false"}}}}}}}
"""

# "show ip route 192.0.2.1/32 vrf default | json" when there is no such route.
ROUTE_JSON_ABSENT = """\
{"TABLE_vrf": {"ROW_vrf": {"vrf-name-out": "default", "TABLE_addrf": {"ROW_addrf": {"addrf": "ipv4"}}}}}
"""

# "show ip bgp summary vrf default" with three Established peers.
BGP_SUMMARY = """\
BGP summary information for VRF default, address family IPv4 Unicast
BGP router identifier 10.255.0.1, local AS number 64500
BGP table version is 10, IPv4 Unicast config peers 3, capable peers 3
3 network entries and 6 paths using 1164 bytes of memory
BGP attribute entries [6/2160], BGP AS path entries [2/12]
BGP community entries [0/0], BGP clusterlist entries [0/0]

Neighbor        V    AS    MsgRcvd    MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
10.0.12.1       4 64500          7          5       10    0    0 00:01:31 3
10.0.13.1       4 64500          5          5       10    0    0 00:01:32 1
10.0.14.1       4 64496          6          5       10    0    0 00:01:31 2
"""

# The same output with 10.0.14.1 edited to Idle.
BGP_SUMMARY_IDLE = """\
BGP summary information for VRF default, address family IPv4 Unicast
BGP router identifier 10.255.0.1, local AS number 64500
BGP table version is 10, IPv4 Unicast config peers 3, capable peers 3
3 network entries and 6 paths using 1164 bytes of memory
BGP attribute entries [6/2160], BGP AS path entries [2/12]
BGP community entries [0/0], BGP clusterlist entries [0/0]

Neighbor        V    AS    MsgRcvd    MsgSent   TblVer  InQ OutQ Up/Down  State/PfxRcd
10.0.12.1       4 64500          7          5       10    0    0 00:01:31 3
10.0.13.1       4 64500          5          5       10    0    0 00:01:32 1
10.0.14.1       4 64496          6          5       10    0    0 00:01:31 Idle
"""


@pytest.fixture()
def nxos_node() -> NodeInfo:
    return NodeInfo(
        name="r1", kind="cisco_n9kv", profile=CISCO_N9KV, management_ip="1.2.3.4"
    )


def _patch_run_command(monkeypatch, module, output: str) -> None:
    monkeypatch.setattr(module, "run_command", lambda *a, **k: output)


class TestNxosHealthIsis:
    def test_up(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, ISIS_ADJACENCY_UP)
        assert health.check_isis_up(nxos_node) is True

    def test_init(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, ISIS_ADJACENCY_INIT)
        assert health.check_isis_up(nxos_node) is False

    def test_not_configured(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, health, ISIS_NO_PROCESS)
        assert health.check_isis_up(nxos_node) is None


class TestNxosValidateRouteExists:
    def test_route_present(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_PRESENT)
        result = validate.check_route_exists(nxos_node, "default", "2.2.2.2/32")
        assert result.passed

    def test_route_absent(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_ABSENT)
        result = validate.check_route_exists(nxos_node, "default", "3.3.3.3/32")
        assert not result.passed


class TestNxosValidateRouteNextHops:
    def test_match(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_IBGP)
        result = validate.check_route_next_hops(
            nxos_node, "default", "192.0.2.64/26", ["10.0.12.1"], 10
        )
        assert result.passed, result.detail
        assert result.detail == "192.0.2.64/26: via ['10.0.12.1'], metric 10"

    def test_wrong_next_hop(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_IBGP)
        result = validate.check_route_next_hops(
            nxos_node, "default", "192.0.2.64/26", ["10.0.14.1"], None
        )
        assert not result.passed

    def test_wrong_metric(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_IBGP)
        result = validate.check_route_next_hops(
            nxos_node, "default", "192.0.2.64/26", ["10.0.12.1"], 100
        )
        assert not result.passed

    def test_ecmp_best_paths_only(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_ECMP)
        result = validate.check_route_next_hops(
            nxos_node, "default", "192.0.2.64/26", ["10.0.12.1", "10.0.13.1"], 10
        )
        assert result.passed, result.detail
        assert (
            result.detail == "192.0.2.64/26: via ['10.0.12.1', '10.0.13.1'], metric 10"
        )

    def test_malformed(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_NO_PATHS)
        with pytest.raises(KeyError):
            validate.check_route_next_hops(
                nxos_node, "default", "192.0.2.64/26", ["10.0.12.1"], None
            )

    def test_absent(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, ROUTE_JSON_ABSENT)
        result = validate.check_route_next_hops(
            nxos_node, "default", "192.0.2.1/32", ["10.0.12.1"], None
        )
        assert not result.passed
        assert result.detail == "192.0.2.1/32: no route"


class TestNxosValidateBgpPeer:
    def test_established(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY)
        result = validate.check_bgp_peer_established(nxos_node, "10.0.14.1")
        assert result.passed, result.detail

    def test_idle(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY_IDLE)
        result = validate.check_bgp_peer_established(nxos_node, "10.0.14.1")
        assert not result.passed
        assert result.detail == "10.0.14.1: Idle"

    def test_not_found(self, monkeypatch, nxos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, validate, BGP_SUMMARY)
        result = validate.check_bgp_peer_established(nxos_node, "10.0.99.1")
        assert not result.passed
        assert result.detail == "10.0.99.1: peer not found"
