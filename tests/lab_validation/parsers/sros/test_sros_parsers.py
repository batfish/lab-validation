"""Unit tests for the SR OS state-tree JSON parsers, against captured lab data.

Each parser has a "full model" test that takes the raw captured state file and
asserts the *entire* parsed model (every field of every object, by whole-object
equality), plus targeted tests for the non-obvious bits (attr-set join, as-path
flattening, optional/empty containers).
"""

import json
from pathlib import Path

import pytest

from lab_validation.parsers.sros.commands.bgp_neighbors import (
    parse_bgp_neighbors_json,
)
from lab_validation.parsers.sros.commands.bgp_routes import (
    _parse_as_path,
    _parse_communities,
    parse_bgp_rib_json,
    parse_bgp_rib_out_json,
)
from lab_validation.parsers.sros.commands.interfaces import (
    SrosBinding,
    SrosShowRow,
    parse_ies_interfaces_show,
    parse_interface_state_json,
    parse_router_interface_rows_show,
)
from lab_validation.parsers.sros.commands.routes import parse_route_table_json
from lab_validation.parsers.sros.models.bgp_neighbors import SrosBgpNeighbor
from lab_validation.parsers.sros.models.interfaces import SrosInterface
from lab_validation.parsers.sros.models.routes import SrosBgpRoute, SrosIpRoute

# The captured r1 (SR-SIM) state from the sros_ceos_ebgp lab.
_R1_SHOW = (
    Path(__file__).resolve().parents[4] / "snapshots" / "sros_ceos_ebgp" / "show" / "r1"
)


def _read(name: str) -> str:
    return (_R1_SHOW / name).read_text()


# --- interfaces -----------------------------------------------------------------


def test_parse_ies_interfaces_show() -> None:
    """Only IES rows are returned; a long name wraps and an address may be absent."""
    text = """
Interface-Name                   Adm       Opr(v4/v6)  Mode    Port/SapId
   IP-Address                                                  PfxState
-------------------------------------------------------------------------------
To-P1                            Up        Up/Down     Network 1/1/c1/1
   172.16.10.0/31                                              n/a
to-CEA-VLAN500                   Up        Up/Down     IES     rvpls
   192.168.50.254/24                                           n/a
an-interface-name-longer-than-the-column
                                 Down      Down/Down   IES     1/1/c2/1:60
   -                                                           -
-------------------------------------------------------------------------------
"""
    assert parse_ies_interfaces_show(text) == [
        SrosInterface(
            name="to-CEA-VLAN500",
            oper_up=True,
            ipv4_up=True,
            primary_address="192.168.50.254",
            prefix="192.168.50.254/24",
            admin_up=True,
        ),
        SrosInterface(
            name="an-interface-name-longer-than-the-column",
            oper_up=False,
            ipv4_up=False,
            primary_address=None,
            port="1/1/c2/1",
            vlan=60,
            admin_up=False,
        ),
    ]


def test_parse_router_interface_rows_show() -> None:
    text = """
system                           Up        Up/Down     Network system
   1.1.1.1/32                                                  n/a
lo1                              Up        Up/Down     Network loopback
to-r2                            Up        Up/Down     Network 1/1/c1/1
to-r3                            Up        Up/Down     Network 1/1/c1/1:100
to-r4                            Up        Up/Down     Network lag-1
an-interface-name-longer-than-the-column
                                 Down      Down/Down   IES     1/1/2:60
to-ce                            Up        Up/Down     IES     rvpls
no-port                          Up        Down/Down   Network n/a
   10.0.3.0/31                                                 n/a
"""
    assert parse_router_interface_rows_show(text) == {
        "system": SrosShowRow(admin_up=True, binding=SrosBinding(loopback=True)),
        "lo1": SrosShowRow(admin_up=True, binding=SrosBinding(loopback=True)),
        "to-r2": SrosShowRow(admin_up=True, binding=SrosBinding(port="1/1/c1/1")),
        "to-r3": SrosShowRow(
            admin_up=True, binding=SrosBinding(port="1/1/c1/1", vlan=100)
        ),
        "to-r4": SrosShowRow(admin_up=True, binding=SrosBinding(port="lag-1")),
        "an-interface-name-longer-than-the-column": SrosShowRow(
            admin_up=False, binding=SrosBinding(port="1/1/2", vlan=60)
        ),
        "to-ce": SrosShowRow(admin_up=True, binding=SrosBinding()),
        "no-port": SrosShowRow(admin_up=True, binding=SrosBinding()),
    }


@pytest.mark.parametrize("binding", ["1/1/c1/1:*", "1/1/c1/1:100.200", "pxc-1"])
def test_parse_router_interface_rows_show_unknown(binding: str) -> None:
    row = f"to-r2    Up        Up/Down     Network {binding}\n"
    with pytest.raises(AssertionError):
        parse_router_interface_rows_show(row)


def _vprn_state(**kwargs) -> str:
    entry = {"interface-name": "to-ce", "oper-state": "up", **kwargs}
    return json.dumps({"nokia-state:interface": [entry]})


def test_parse_interface_state_sap() -> None:
    (iface,) = parse_interface_state_json(
        _vprn_state(sap=[{"sap-id": "1/1/c10/1:300"}])
    )
    assert (iface.port, iface.vlan, iface.loopback) == ("1/1/c10/1", 300, False)


def test_parse_interface_state_unknown_sap_encapsulation() -> None:
    with pytest.raises(AssertionError):
        parse_interface_state_json(_vprn_state(sap=[{"sap-id": "1/1/c10/1:*"}]))


def test_parse_interfaces_full_model() -> None:
    """Whole-object equality of every interface parsed from the captured state."""
    ifaces = parse_interface_state_json(
        _read("info_json_state_router_Base_interface.txt")
    )
    assert ifaces == [
        SrosInterface(
            name="system",
            oper_up=True,
            ipv4_up=True,
            primary_address="1.1.1.1",
            if_index=1,
            mtu=1500,
        ),
        SrosInterface(
            name="to-r2",
            oper_up=True,
            ipv4_up=True,
            primary_address="10.0.0.0",
            if_index=2,
            mtu=8922,
        ),
    ]


def test_parse_interfaces_no_ipv4_container() -> None:
    """An interface with no ipv4/primary container parses with no address (ipv4 down)."""
    text = """{
      "nokia-state:interface": [
        {"interface-name": "bare", "oper-state": "up"}
      ]
    }"""
    assert parse_interface_state_json(text) == [
        SrosInterface(name="bare", oper_up=True, ipv4_up=False, primary_address=None)
    ]


# --- route table ----------------------------------------------------------------


def test_parse_route_table_full_model() -> None:
    """Whole-object equality of every route parsed from the captured route-table.

    Passes the if-index -> name map (system=1, to-r2=2) so connected-route
    next-hop interfaces resolve; the learned BGP route keeps its next-hop IP.
    """
    routes = parse_route_table_json(
        _read("info_json_state_router_Base_route-table.txt"),
        "default",
        {1: "system", 2: "to-r2"},
    )
    assert routes == [
        SrosIpRoute(
            network="1.1.1.1/32",
            vrf="default",
            protocol="local",
            next_hop_ip=None,
            next_hop_interface="system",
            preference=0,
            metric=0,
        ),
        SrosIpRoute(
            network="2.2.2.2/32",
            vrf="default",
            protocol="bgp",
            next_hop_ip="10.0.0.1",
            next_hop_interface=None,
            preference=170,
            metric=0,
        ),
        SrosIpRoute(
            network="10.0.0.0/31",
            vrf="default",
            protocol="local",
            next_hop_ip=None,
            next_hop_interface="to-r2",
            preference=0,
            metric=0,
        ),
    ]


def test_parse_route_table_ipv6_skipped() -> None:
    """Only the ipv4-unicast table is modeled; an ipv6 sibling is ignored, not crashed."""
    text = """{
      "nokia-state:unicast": {
        "ipv4": {"route": [
          {"ipv4-prefix": "5.5.5.5/32", "protocol": "static", "preference": 5,
           "nexthop": [{"nexthop-ip": "1.2.3.4", "metric": 7}]}
        ]},
        "ipv6": {"route": [{"ipv6-prefix": "::/0"}]}
      }
    }"""
    assert parse_route_table_json(text, "default") == [
        SrosIpRoute(
            network="5.5.5.5/32",
            vrf="default",
            protocol="static",
            next_hop_ip="1.2.3.4",
            preference=5,
            metric=7,
        )
    ]


def test_parse_route_table_ecmp_one_route_per_nexthop() -> None:
    """An ECMP route (multiple next-hops) yields one SrosIpRoute per next-hop, so it
    compares like-for-like against Batfish's per-next-hop ECMP routes."""
    text = """{
      "nokia-state:unicast": {
        "ipv4": {"route": [
          {"ipv4-prefix": "192.0.2.0/24", "protocol": "static", "preference": 5,
           "nexthop": [
             {"nexthop-ip": "10.0.0.1", "metric": 1},
             {"nexthop-ip": "10.0.1.1", "metric": 1}
           ]}
        ]}
      }
    }"""
    assert parse_route_table_json(text, "default") == [
        SrosIpRoute(
            network="192.0.2.0/24",
            vrf="default",
            protocol="static",
            next_hop_ip="10.0.0.1",
            preference=5,
            metric=1,
        ),
        SrosIpRoute(
            network="192.0.2.0/24",
            vrf="default",
            protocol="static",
            next_hop_ip="10.0.1.1",
            preference=5,
            metric=1,
        ),
    ]


def test_parse_route_table_empty_object_is_no_routes() -> None:
    """An empty object ({}) — the response for an unconfigured VPRN state path —
    yields no routes rather than crashing on a missing top-level key."""
    assert parse_route_table_json("{}", "red") == []


def test_parse_interfaces_empty_object_is_no_interfaces() -> None:
    """An empty interface state object ({}) yields no interfaces, not a crash."""
    assert parse_interface_state_json("{}") == []


# --- BGP RIB --------------------------------------------------------------------


def test_parse_bgp_rib_full_model() -> None:
    """Whole-object equality of every BGP RIB route (attrs joined from attr-sets)."""
    routes = parse_bgp_rib_json(
        _read("info_json_state_router_Base_bgp_rib.txt"), "default"
    )
    assert routes == [
        SrosBgpRoute(
            network="1.1.1.1/32",
            vrf="default",
            owner="local",
            neighbor="0.0.0.0",
            next_hop_ip="0.0.0.0",
            origin_type="igp",
            med=None,
            as_path=[],
            used=True,
            valid=True,
            best=True,
        ),
        SrosBgpRoute(
            network="2.2.2.2/32",
            vrf="default",
            owner="bgp",
            neighbor="10.0.0.1",
            next_hop_ip="10.0.0.1",
            origin_type="igp",
            med=None,
            as_path=[65002],
            used=True,
            valid=True,
            best=True,
        ),
        SrosBgpRoute(
            network="10.0.0.0/31",
            vrf="default",
            owner="local",
            neighbor="0.0.0.0",
            next_hop_ip="0.0.0.0",
            origin_type="igp",
            med=None,
            as_path=[],
            used=True,
            valid=True,
            best=True,
        ),
    ]


def test_parse_bgp_rib_out_carries_advertised_attributes() -> None:
    """The advertised (rib-out-post) routes carry the export-policy-set attributes
    — community, MED, prepended AS-path — joined from their attr-sets.

    Uses the BGP-policy lab where r1 sets community 65001:100 / MED 50 / prepend on
    its system prefix and MED 200 on its loopback. This confirms communities and
    advanced BGP attributes ARE present in the SR OS bgp-rib state (on the rib-out
    view), not just observable via the cEOS peer.
    """
    bgp_rib = (
        Path(__file__).resolve().parents[4]
        / "snapshots"
        / "sros_bgp_policy"
        / "show"
        / "r1"
        / "info_json_state_router_Base_bgp_rib.txt"
    ).read_text()
    advertised = {r.network: r for r in parse_bgp_rib_out_json(bgp_rib, "default")}

    system = advertised["1.1.1.1/32"]
    assert system.communities == ("65001:100",)
    assert system.med == 50
    assert list(system.as_path) == [65001, 65001, 65001]
    assert system.rib_view == "rib-out-post"

    lo = advertised["192.168.1.1/32"]
    assert lo.communities == ()
    assert lo.med == 200
    assert list(lo.as_path) == [65001]


def test_parse_bgp_rib_med_join() -> None:
    """A route whose attr-set carries a MED gets it joined onto the route."""
    text = """{
      "nokia-state:ipv4-unicast": {"local-rib": {"routes": [
        {"prefix": "7.7.7.7/32", "neighbor": "10.0.0.1", "owner": "bgp", "attr-id": "3",
         "used-route": true, "valid-route": true, "best-route": false}
      ]}},
      "nokia-state:attr-sets": {"attr-set": [
        {"index": "3", "origin": "incomplete", "next-hop": "10.0.0.1", "med": 50}
      ]}
    }"""
    assert parse_bgp_rib_json(text, "default") == [
        SrosBgpRoute(
            network="7.7.7.7/32",
            vrf="default",
            owner="bgp",
            neighbor="10.0.0.1",
            next_hop_ip="10.0.0.1",
            origin_type="incomplete",
            med=50,
            as_path=[],
            used=True,
            valid=True,
            best=False,
        )
    ]


def test_parse_bgp_rib_missing_attr_set() -> None:
    """A route referencing an absent attr-id degrades to empty attributes, not a crash."""
    text = """{
      "nokia-state:ipv4-unicast": {"local-rib": {"routes": [
        {"prefix": "8.8.8.8/32", "neighbor": "0.0.0.0", "owner": "local", "attr-id": "99",
         "used-route": true, "valid-route": false, "best-route": true}
      ]}},
      "nokia-state:attr-sets": {"attr-set": []}
    }"""
    assert parse_bgp_rib_json(text, "default") == [
        SrosBgpRoute(
            network="8.8.8.8/32",
            vrf="default",
            owner="local",
            neighbor="0.0.0.0",
            next_hop_ip=None,
            origin_type="",
            med=None,
            as_path=[],
            used=True,
            valid=False,
            best=True,
        )
    ]


def test_parse_as_path_multi_segment() -> None:
    """The nested segment/as-numbers structure flattens to an ordered ASN list."""
    as_path = {
        "segment": [
            {
                "type": "as-sequence",
                "as-numbers": [
                    {"as-number": 65001},
                    {"as-number": 65002},
                ],
            },
            {"type": "as-sequence", "as-numbers": [{"as-number": 65003}]},
        ]
    }
    assert _parse_as_path(as_path) == [65001, 65002, 65003]
    assert _parse_as_path(None) == []
    assert _parse_as_path({}) == []


def test_parse_communities_canonicalizes_well_known() -> None:
    """SR OS renders well-known communities symbolically; they are canonicalized to
    the numeric form Batfish uses, while AS:N communities pass through unchanged."""
    obj = {
        "community": [
            {"community-value": "65001:100"},
            {"community-value": "no-export"},
            {"community-value": "no-advertise"},
        ]
    }
    assert _parse_communities(obj) == ("65001:100", "65535:65281", "65535:65282")
    assert _parse_communities(None) == ()


def test_parse_communities_unknown_symbolic_raises() -> None:
    """An unrecognized symbolic community raises (so a contributor adds the mapping)
    rather than silently passing a value that cannot match Batfish's numeric form."""
    with pytest.raises(AssertionError, match="unknown SR OS symbolic community"):
        _parse_communities({"community": [{"community-value": "bogus-well-known"}]})


def test_parse_bgp_neighbors_json() -> None:
    text = (
        Path(__file__).resolve().parents[4]
        / "snapshots/sros_misconfig/show/r1"
        / "info_json_state_router_Base_bgp_neighbor.txt"
    ).read_text()
    assert parse_bgp_neighbors_json(text) == [
        SrosBgpNeighbor(peer="10.0.0.1", session_state="Active")
    ]


def test_parse_bgp_neighbors_json_none() -> None:
    assert parse_bgp_neighbors_json("{\n}\n") == []


def test_parse_bgp_neighbors_json_unknown_shape() -> None:
    with pytest.raises(AssertionError):
        parse_bgp_neighbors_json('{"nokia-state:group": []}')
