import math
import shutil
from pathlib import Path

import pytest
from pybatfish.datamodel import NextHopDiscard, NextHopInterface, NextHopIp

from lab_validation.parsers.sros.models.interfaces import SrosInterface
from lab_validation.parsers.sros.models.routes import SrosBgpRoute, SrosIpRoute
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.SrosValidator import SrosValidator


def _iface_props(**kwargs) -> InterfaceProperties:
    base = dict(
        name="to-r2",
        active=True,
        all_prefixes=["10.0.0.0/31"],
        allowed_vlans=None,
        bandwidth=1000000000,
        description=None,
        mtu=1500,
        speed=1000000000,
        switchport=False,
        switchport_mode=None,
        vrf="default",
    )
    base.update(kwargs)
    return InterfaceProperties(**base)


def _main_route(**kwargs) -> MainRibRoute:
    base = dict(
        vrf="default",
        network="2.2.2.2/32",
        next_hop=NextHopIp(ip="10.0.0.1"),
        protocol="bgp",
        metric=0,
        admin=170,
        tag=None,
    )
    base.update(kwargs)
    return MainRibRoute(**base)


def _bgp_route(**kwargs) -> BgpRibRoute:
    base = dict(
        vrf="default",
        network="2.2.2.2/32",
        next_hop=NextHopIp(ip="10.0.0.1"),
        protocol="bgp",
        as_path=(65002,),
        metric=0,
        local_preference=100,
        communities=(),
        origin_protocol="bgp",
        origin_type="igp",
        weight=0,
        tag=None,
    )
    base.update(kwargs)
    return BgpRibRoute(**base)


def _sros_iface(**kwargs) -> SrosInterface:
    base = dict(name="to-r2", oper_up=True, ipv4_up=True, primary_address="10.0.0.0")
    base.update(kwargs)
    return SrosInterface(**base)


def _sros_route(**kwargs) -> SrosIpRoute:
    base = dict(
        network="2.2.2.2/32",
        vrf="default",
        protocol="bgp",
        next_hop_ip="10.0.0.1",
        preference=170,
        metric=0,
    )
    base.update(kwargs)
    return SrosIpRoute(**base)


def _sros_bgp_route(**kwargs) -> SrosBgpRoute:
    base = dict(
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
    )
    base.update(kwargs)
    return SrosBgpRoute(**base)


# --- protocol mapping -----------------------------------------------------------


def test_protocol_cost() -> None:
    assert SrosValidator._protocol_cost("local", "connected") == []
    assert SrosValidator._protocol_cost("bgp", "bgp") == []
    # SR OS reports both eBGP and iBGP learned routes as "bgp"; Batfish labels an
    # iBGP-learned main-RIB route "ibgp", so SR OS "bgp" must match either.
    assert SrosValidator._protocol_cost("bgp", "ibgp") == []
    assert SrosValidator._protocol_cost("static", "static") == []
    assert SrosValidator._protocol_cost("isis", "isis") == []
    # Incompatible protocols never pair.
    assert SrosValidator._protocol_cost("bgp", "connected") == [("protocol", math.inf)]


# --- main RIB next-hop ----------------------------------------------------------


def test_next_hop_cost_local_route() -> None:
    # A local/connected route's next-hop is its egress interface (resolved from
    # if-index): it matches a Batfish NextHopInterface with the SAME name...
    local = SrosIpRoute(
        network="1.1.1.1/32",
        vrf="default",
        protocol="local",
        next_hop_ip=None,
        next_hop_interface="system",
        preference=0,
        metric=0,
    )
    assert (
        SrosValidator._next_hop_cost(local, NextHopInterface(interface="system")) == []
    )
    # ...but a different interface name mismatches.
    assert SrosValidator._next_hop_cost(local, NextHopInterface(interface="to-r2")) == [
        ("nhint", 1.0)
    ]
    # ...and a Batfish IP next-hop mismatches (SR OS reported an interface).
    assert SrosValidator._next_hop_cost(local, NextHopIp(ip="10.0.0.1")) == [
        ("nhip", 1.0)
    ]


def test_next_hop_cost_blackhole() -> None:
    # A blackhole route has neither next-hop IP nor interface; matches discard.
    bh = SrosIpRoute(
        network="198.51.100.0/24",
        vrf="default",
        protocol="static",
        next_hop_ip=None,
        next_hop_interface=None,
        preference=5,
        metric=1,
    )
    assert SrosValidator._next_hop_cost(bh, NextHopDiscard()) == []
    assert SrosValidator._next_hop_cost(bh, NextHopIp(ip="10.0.0.1")) == [
        ("asymmetric discard next hop", 5.0)
    ]


def test_next_hop_cost_bgp_route() -> None:
    bgp = SrosIpRoute(
        network="2.2.2.2/32",
        vrf="default",
        protocol="bgp",
        next_hop_ip="10.0.0.1",
        preference=170,
        metric=0,
    )
    assert SrosValidator._next_hop_cost(bgp, NextHopIp(ip="10.0.0.1")) == []
    assert SrosValidator._next_hop_cost(bgp, NextHopIp(ip="9.9.9.9")) == [("nhip", 1.0)]


def test_next_hop_cost_interface_with_ip() -> None:
    # A resolved static/IGP route reports both an egress interface (if-index) and a
    # next-hop IP; Batfish models it as a NextHopInterface carrying that IP. Both
    # the interface name and the IP must match.
    route = _sros_route(next_hop_ip="10.0.0.1", next_hop_interface="to-r2")
    assert (
        SrosValidator._next_hop_cost(
            route, NextHopInterface(interface="to-r2", ip="10.0.0.1")
        )
        == []
    )
    # wrong IP -> nhip; wrong interface -> nhint.
    assert SrosValidator._next_hop_cost(
        route, NextHopInterface(interface="to-r2", ip="9.9.9.9")
    ) == [("nhip", 1.0)]
    assert SrosValidator._next_hop_cost(
        route, NextHopInterface(interface="other", ip="10.0.0.1")
    ) == [("nhint", 1.0)]


def test_diff_routes_cost_vrf_mismatch() -> None:
    # Same prefix in a different VRF must never pair (infinite cost).
    sros = _sros_route(network="2.2.2.2/32", vrf="red")
    assert SrosValidator._diff_routes_cost(
        sros, _main_route(network="2.2.2.2/32", vrf="blue")
    ) == [("vrf", math.inf)]


def test_diff_bgp_routes_cost_vrf_mismatch() -> None:
    sros = _sros_bgp_route(network="2.2.2.2/32", vrf="red")
    assert SrosValidator._diff_bgp_routes_cost(
        sros, _bgp_route(network="2.2.2.2/32", vrf="blue")
    ) == [("vrf", math.inf)]


# --- main RIB cost --------------------------------------------------------------


def test_diff_routes_cost_match() -> None:
    sros = SrosIpRoute(
        network="2.2.2.2/32",
        vrf="default",
        protocol="bgp",
        next_hop_ip="10.0.0.1",
        preference=170,
        metric=0,
    )
    assert SrosValidator._diff_routes_cost(sros, _main_route()) == []


def test_diff_routes_cost_network_mismatch() -> None:
    sros = SrosIpRoute(
        network="2.2.2.2/32",
        vrf="default",
        protocol="bgp",
        next_hop_ip="10.0.0.1",
        preference=170,
        metric=0,
    )
    assert SrosValidator._diff_routes_cost(sros, _main_route(network="3.3.3.3/32")) == [
        ("network", math.inf)
    ]


def test_diff_routes_cost_admin_and_metric() -> None:
    # A non-BGP route (static): both admin (preference) and metric are compared.
    sros = SrosIpRoute(
        network="2.2.2.2/32",
        vrf="default",
        protocol="static",
        next_hop_ip="10.0.0.1",
        preference=99,
        metric=5,
    )
    cost = SrosValidator._diff_routes_cost(
        sros, _main_route(protocol="static", admin=170, metric=0)
    )
    assert ("admin", 2.0) in cost
    assert ("metric", 1.0) in cost


def test_diff_routes_cost_bgp_metric_skipped() -> None:
    # For a BGP route the main-RIB metric differs by design (Batfish carries the
    # BGP MED into the main-RIB metric; the SR OS route-table reports the IGP
    # cost to the next-hop), so the main-RIB metric is NOT compared — the MED is
    # validated on the BGP RIB instead. The admin distance is still compared.
    sros = SrosIpRoute(
        network="2.2.2.2/32",
        vrf="default",
        protocol="bgp",
        next_hop_ip="10.0.0.1",
        preference=170,
        metric=0,
    )
    cost = SrosValidator._diff_routes_cost(sros, _main_route(admin=170, metric=50))
    assert ("metric", 1.0) not in cost
    assert cost == []


# --- BGP RIB cost ---------------------------------------------------------------


def test_diff_bgp_routes_cost_learned_match() -> None:
    sros = SrosBgpRoute(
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
    )
    assert SrosValidator._diff_bgp_routes_cost(sros, _bgp_route()) == []


def test_bgp_next_hop_cost_discard_aggregate() -> None:
    # An aggregate advertised into BGP has an explicit 0.0.0.0 next-hop on SR OS; Batfish
    # models the aggregate as a discard route. They match (the None case is covered by
    # test_bgp_next_hop_cost_local_origin_discard).
    assert SrosValidator._bgp_next_hop_cost("0.0.0.0", NextHopDiscard()) == []


def test_diff_bgp_routes_cost_as_path_mismatch() -> None:
    sros = SrosBgpRoute(
        network="2.2.2.2/32",
        vrf="default",
        owner="bgp",
        neighbor="10.0.0.1",
        next_hop_ip="10.0.0.1",
        origin_type="igp",
        med=None,
        as_path=[65999],
        used=True,
        valid=True,
        best=True,
    )
    assert SrosValidator._diff_bgp_routes_cost(sros, _bgp_route()) == [("as_path", 1.0)]


# (A locally-originated route never reaches _diff_bgp_routes_cost: validate_bgp_rib_routes
# filters to owner == "bgp" learned routes — see test_validate_bgp_rib_routes_filters_local_rib_artifacts.)


# --- interface comparison -------------------------------------------------------


def test_compare_interface_match() -> None:
    sros = SrosInterface(
        name="to-r2", oper_up=True, ipv4_up=True, primary_address="10.0.0.0"
    )
    assert SrosValidator._compare_interface(sros, _iface_props()) == {}


def test_compare_interface_active_mismatch() -> None:
    sros = SrosInterface(
        name="to-r2", oper_up=False, ipv4_up=False, primary_address="10.0.0.0"
    )
    diff = SrosValidator._compare_interface(sros, _iface_props(active=True))
    assert "active" in diff


def test_compare_interface_address_mismatch() -> None:
    sros = SrosInterface(
        name="to-r2", oper_up=True, ipv4_up=True, primary_address="10.0.0.0"
    )
    diff = SrosValidator._compare_interface(
        sros, _iface_props(all_prefixes=["192.0.2.1/24"])
    )
    assert "address" in diff


def test_compare_interface_no_address_either_side() -> None:
    # An interface with no IP on either side (e.g. an unnumbered/L2 interface) is a match.
    sros = _sros_iface(primary_address=None)
    assert SrosValidator._compare_interface(sros, _iface_props(all_prefixes=[])) == {}


def test_compare_interface_batfish_has_address_sros_none() -> None:
    sros = _sros_iface(primary_address=None)
    diff = SrosValidator._compare_interface(
        sros, _iface_props(all_prefixes=["10.0.0.0/31"])
    )
    assert "address" in diff


@pytest.mark.parametrize(
    "sros, batfish, ports, expected",
    [
        pytest.param(
            {"port": "1/1/c1/1", "vlan": 100},
            {"interface_type": "LOGICAL", "encapsulation_vlan": 100},
            {"1/1/c1/1"},
            set(),
            id="tagged-port",
        ),
        pytest.param(
            {"port": "1/1/c1/1", "vlan": 100},
            {"interface_type": "LOGICAL"},
            {"1/1/c1/1:100"},
            {"port", "encapsulation_vlan"},
            id="tag-in-port-name",
        ),
        pytest.param(
            {"port": "1/1/c1/1"},
            {"interface_type": "LOOPBACK"},
            set(),
            {"type", "port"},
            id="port-read-as-loopback",
        ),
        pytest.param(
            {"port": "1/1/c1/1"},
            {"interface_type": "LOGICAL", "encapsulation_vlan": 100},
            {"1/1/c1/1"},
            {"encapsulation_vlan"},
            id="extra-vlan",
        ),
        pytest.param(
            {"loopback": True},
            {"interface_type": "LOOPBACK"},
            set(),
            set(),
            id="loopback",
        ),
        pytest.param(
            {"loopback": True},
            {"interface_type": "LOGICAL"},
            set(),
            {"type"},
            id="loopback-read-as-logical",
        ),
        pytest.param({}, {"interface_type": "LOGICAL"}, set(), set(), id="rvpls"),
    ],
)
def test_compare_interface_binding(
    sros: dict, batfish: dict, ports: set[str], expected: set[str]
) -> None:
    diff = SrosValidator._compare_interface(
        _sros_iface(**sros), _iface_props(**batfish), ports
    )
    assert set(diff) == expected


# --- interface set comparison (the orchestration) -------------------------------


def test_compare_all_interfaces_match() -> None:
    sros = [
        _sros_iface(name="system", primary_address="1.1.1.1"),
        _sros_iface(name="to-r2", primary_address="10.0.0.0"),
    ]
    batfish = [
        _iface_props(name="system", all_prefixes=["1.1.1.1/32"]),
        _iface_props(name="to-r2", all_prefixes=["10.0.0.0/31"]),
    ]
    assert SrosValidator._compare_all_interfaces(sros, batfish) == {}


def test_compare_all_interfaces_skips_physical_ports() -> None:
    # Batfish models the L3 router-interface "to-r2" plus its synthetic PHYSICAL port
    # "1/1/c1/1" (the Layer-1 endpoint). The device interface-state tree lists only the
    # L3 interface, so the PHYSICAL port must be ignored, not flagged as "extra".
    sros = [_sros_iface(name="to-r2", primary_address="10.0.0.0")]
    batfish = [
        _iface_props(
            name="to-r2", all_prefixes=["10.0.0.0/31"], interface_type="LOGICAL"
        ),
        _iface_props(name="1/1/c1/1", all_prefixes=[], interface_type="PHYSICAL"),
    ]
    assert SrosValidator._compare_all_interfaces(sros, batfish) == {}


def test_compare_all_interfaces_skips_aggregated_lag() -> None:
    # When the L3 interface binds a LAG, Batfish models the AGGREGATED "lag-1" plus its
    # PHYSICAL member ports. The device interface-state tree lists only the L3 interface
    # ("to-r2"), so both the AGGREGATED LAG and the PHYSICAL members must be ignored.
    sros = [_sros_iface(name="to-r2", primary_address="10.0.0.0")]
    batfish = [
        _iface_props(
            name="to-r2", all_prefixes=["10.0.0.0/31"], interface_type="LOGICAL"
        ),
        _iface_props(name="lag-1", all_prefixes=[], interface_type="AGGREGATED"),
        _iface_props(name="1/1/c1/1", all_prefixes=[], interface_type="PHYSICAL"),
        _iface_props(name="1/1/c2/1", all_prefixes=[], interface_type="PHYSICAL"),
    ]
    assert SrosValidator._compare_all_interfaces(sros, batfish) == {}


@pytest.mark.parametrize("port_type", ["PHYSICAL", "AGGREGATED"])
def test_compare_all_interfaces_finds_bound_port(port_type: str) -> None:
    sros = [_sros_iface(name="to-r2", port="lag-1")]
    logical = _iface_props(name="to-r2", interface_type="LOGICAL")
    port = _iface_props(name="lag-1", all_prefixes=[], interface_type=port_type)
    assert SrosValidator._compare_all_interfaces(sros, [logical, port]) == {}
    assert set(SrosValidator._compare_all_interfaces(sros, [logical])["to-r2"]) == {
        "port"
    }


def test_compare_all_interfaces_extra_in_batfish() -> None:
    # Batfish has an interface the device does not report.
    diffs = SrosValidator._compare_all_interfaces(
        [_sros_iface(name="to-r2")],
        [_iface_props(name="to-r2"), _iface_props(name="to-r3")],
    )
    assert set(diffs) == {"to-r3"}
    assert "Extra interface in Batfish" in diffs["to-r3"]


def test_compare_all_interfaces_missing_in_batfish() -> None:
    # Device has an interface Batfish did not create.
    diffs = SrosValidator._compare_all_interfaces(
        [_sros_iface(name="to-r2"), _sros_iface(name="to-r3")],
        [_iface_props(name="to-r2")],
    )
    assert set(diffs) == {"to-r3"}
    assert "Missing interface in Batfish" in diffs["to-r3"]


def test_compare_all_interfaces_case_insensitive() -> None:
    # Names are matched case-insensitively (device "System" vs Batfish "system").
    diffs = SrosValidator._compare_all_interfaces(
        [_sros_iface(name="System", primary_address="1.1.1.1")],
        [_iface_props(name="system", all_prefixes=["1.1.1.1/32"])],
    )
    assert diffs == {}


# --- main RIB validation (filter + match orchestration) -------------------------


def test_validate_main_rib_routes_all_match() -> None:
    sros = [
        _sros_route(
            network="1.1.1.1/32",
            protocol="local",
            next_hop_ip=None,
            next_hop_interface="system",
            preference=0,
        ),
        _sros_route(network="2.2.2.2/32", protocol="bgp", next_hop_ip="10.0.0.1"),
    ]
    batfish = [
        _main_route(
            network="1.1.1.1/32",
            protocol="connected",
            next_hop=NextHopInterface(interface="system"),
            admin=0,
        ),
        _main_route(
            network="2.2.2.2/32", protocol="bgp", next_hop=NextHopIp(ip="10.0.0.1")
        ),
    ]
    assert SrosValidator._validate_main_rib_routes(sros, batfish) == {}


def test_validate_main_rib_routes_missing_in_batfish() -> None:
    # Device has a route Batfish does not — must surface, not silently pass.
    sros = [_sros_route(network="2.2.2.2/32"), _sros_route(network="3.3.3.3/32")]
    batfish = [_main_route(network="2.2.2.2/32")]
    failures = SrosValidator._validate_main_rib_routes(sros, batfish)
    assert failures
    assert any("3.3.3.3/32" in k for k in failures)


def test_validate_main_rib_routes_attribute_mismatch() -> None:
    # Same prefix, wrong admin distance -> a non-empty failure with the cost.
    sros = [_sros_route(network="2.2.2.2/32", preference=170)]
    batfish = [_main_route(network="2.2.2.2/32", admin=200)]
    failures = SrosValidator._validate_main_rib_routes(sros, batfish)
    assert failures


# --- BGP RIB validation (the owner=="bgp" grounding decision) -------------------


def test_validate_bgp_rib_routes_filters_local_rib_artifacts() -> None:
    # The SR OS bgp-rib local-RIB over-lists: it includes owner=local connected
    # routes (in-rtm=false) that are NOT in the operational BGP table and NOT in
    # Batfish's BGP RIB. The validator must compare only the learned (owner=="bgp")
    # subset, so those local entries do not show up as missing-in-Batfish failures.
    sros = [
        _sros_bgp_route(
            network="1.1.1.1/32", owner="local", neighbor="0.0.0.0", as_path=[]
        ),
        _sros_bgp_route(
            network="10.0.0.0/31", owner="local", neighbor="0.0.0.0", as_path=[]
        ),
        _sros_bgp_route(network="2.2.2.2/32", owner="bgp", as_path=[65002]),
    ]
    batfish = [_bgp_route(network="2.2.2.2/32", as_path=(65002,))]
    assert SrosValidator._validate_bgp_rib_routes(sros, batfish) == {}


def test_validate_bgp_rib_routes_drops_non_best() -> None:
    # Only best routes are compared; a non-best learned route is ignored.
    sros = [
        _sros_bgp_route(network="2.2.2.2/32", best=True),
        _sros_bgp_route(network="9.9.9.9/32", best=False),
    ]
    batfish = [_bgp_route(network="2.2.2.2/32")]
    assert SrosValidator._validate_bgp_rib_routes(sros, batfish) == {}


def test_validate_bgp_rib_routes_learned_route_missing() -> None:
    # A learned route absent from Batfish must surface as a failure.
    sros = [_sros_bgp_route(network="2.2.2.2/32", owner="bgp")]
    assert SrosValidator._validate_bgp_rib_routes(sros, [])


# --- BGP next-hop cost ----------------------------------------------------------


def test_bgp_next_hop_cost_ip_match() -> None:
    assert SrosValidator._bgp_next_hop_cost("10.0.0.1", NextHopIp(ip="10.0.0.1")) == []


def test_bgp_next_hop_cost_ip_mismatch() -> None:
    assert SrosValidator._bgp_next_hop_cost("10.0.0.1", NextHopIp(ip="9.9.9.9")) == [
        ("nhip", 1.0)
    ]


def test_bgp_next_hop_cost_local_origin_discard() -> None:
    # Locally-originated route: SR OS reports no usable next-hop IP; Batfish uses a
    # discard/own next-hop. Not comparable -> no cost.
    assert SrosValidator._bgp_next_hop_cost(None, NextHopDiscard()) == []


def test_bgp_next_hop_cost_asymmetric() -> None:
    # SR OS has a next-hop IP but Batfish models a non-IP next-hop.
    assert SrosValidator._bgp_next_hop_cost("10.0.0.1", NextHopDiscard()) == [
        ("asymmetric next hop", 5.0)
    ]


def test_diff_bgp_routes_cost_origin_mismatch() -> None:
    sros = _sros_bgp_route(origin_type="egp")
    assert SrosValidator._diff_bgp_routes_cost(sros, _bgp_route(origin_type="igp")) == [
        ("origin_type", 1.0)
    ]


# --- runtime data ---------------------------------------------------------------


def test_get_runtime_data(tmp_path) -> None:
    # get_runtime_data parses the interface state file and reports line status.
    src = (
        Path(__file__).resolve().parents[3]
        / "snapshots"
        / "sros_ceos_ebgp"
        / "show"
        / "r1"
        / "info_json_state_router_Base_interface.txt"
    )
    shutil.copy(src, tmp_path / SrosValidator.INTERFACE_FILENAME)
    shutil.copy(
        src.parent / SrosValidator.SHOW_INTERFACE_FILENAME,
        tmp_path / SrosValidator.SHOW_INTERFACE_FILENAME,
    )
    rt = SrosValidator(tmp_path).get_runtime_data()
    assert set(rt.interfaces) == {"system", "to-r2"}
    assert rt.interfaces["system"].lineUp is True
    assert rt.interfaces["system"].bandwidth is None


def _interface_state_json(name: str, address: str) -> str:
    # Minimal `info json /state ... interface` payload with one L3 interface.
    return (
        '{"nokia-state:interface": [{'
        f'"interface-name": "{name}", "oper-state": "up", "if-index": 5, '
        f'"ipv4": {{"oper-state": "up", "primary": {{"oper-address": "{address}"}}}}'
        "}]}"
    )


def test_parse_interfaces_qualifies_reused_vprn_names(tmp_path) -> None:
    # The same interface name in two VPRNs must yield two distinct, VRF-qualified
    # interfaces (matching Batfish's <vrf>.<name>), not collapse to one. (#203)
    (tmp_path / SrosValidator.INTERFACE_FILENAME).write_text(
        _interface_state_json("system", "10.10.10.1")
    )
    (tmp_path / "info_json_state_service_vprn_RED_interface.txt").write_text(
        _interface_state_json("to-cea", "192.168.30.254")
    )
    (tmp_path / "info_json_state_service_vprn_BLUE_interface.txt").write_text(
        _interface_state_json("to-cea", "192.168.40.254")
    )
    (tmp_path / SrosValidator.SHOW_INTERFACE_FILENAME).write_text(
        "system    Up        Up/Down     Network system\n"
    )
    by_name = {i.name: i for i in SrosValidator(tmp_path)._parse_interfaces()}
    assert set(by_name) == {"system", "RED.to-cea", "BLUE.to-cea"}
    assert by_name["RED.to-cea"].primary_address == "192.168.30.254"
    assert by_name["BLUE.to-cea"].primary_address == "192.168.40.254"


def test_parse_helpers_assert_on_missing_file(tmp_path) -> None:
    # The parse helpers crash (not silently degrade) when a state file is absent.
    v = SrosValidator(tmp_path)
    with pytest.raises(AssertionError):
        v._parse_interfaces()
    with pytest.raises(AssertionError):
        v._parse_routes()
    with pytest.raises(AssertionError):
        v._parse_bgp_routes()


def test_parse_ies_interfaces_and_local_route(tmp_path) -> None:
    """IES interfaces come from ``show router interface``: the state tree omits
    them, so their local routes' if-index is resolved by subnet instead."""
    (tmp_path / SrosValidator.INTERFACE_FILENAME).write_text("{}")
    (tmp_path / SrosValidator.SHOW_INTERFACE_FILENAME).write_text(
        "to-cea                           Up        Up/Down     IES     rvpls\n"
        "   192.168.50.254/24                                           n/a\n"
    )
    (tmp_path / SrosValidator.ROUTE_TABLE_FILENAME).write_text(
        '{"nokia-state:unicast": {"ipv4": {"route": [{'
        '"ipv4-prefix": "192.168.50.0/24", "protocol": "local", "preference": 0,'
        '"nexthop": [{"if-index": 4, "metric": 0}]}]}}}'
    )
    v = SrosValidator(tmp_path)
    assert [i.name for i in v._parse_interfaces()] == ["to-cea"]
    assert [r.next_hop_interface for r in v._parse_routes()] == ["to-cea"]


def test_parse_interfaces_joins_base_binding(tmp_path) -> None:
    (tmp_path / SrosValidator.INTERFACE_FILENAME).write_text(
        _interface_state_json("to-r2", "10.0.0.0")
    )
    (tmp_path / SrosValidator.SHOW_INTERFACE_FILENAME).write_text(
        "to-r2    Up        Up/Down     Network 1/1/c1/1:100\n"
    )
    (iface,) = SrosValidator(tmp_path)._parse_interfaces()
    assert (iface.port, iface.vlan, iface.loopback) == ("1/1/c1/1", 100, False)


def test_parse_vprn_interfaces_binding(tmp_path) -> None:
    path = tmp_path / "info_json_state_service_vprn_RED_interface.txt"
    path.write_text(
        '{"nokia-state:interface": ['
        '{"interface-name": "to-ce", "oper-state": "up",'
        ' "sap": [{"sap-id": "1/1/c10/1:300"}]},'
        '{"interface-name": "lo", "oper-state": "up"}]}'
    )
    assert [
        (i.name, i.port, i.vlan, i.loopback)
        for i in SrosValidator._parse_vprn_interfaces(path)
    ] == [("RED.to-ce", "1/1/c10/1", 300, False), ("RED.lo", None, None, True)]


def test_diff_bgp_routes_cost_med() -> None:
    # A route received without a MED matches Batfish's 0.
    diff = SrosValidator._diff_bgp_routes_cost
    assert diff(_sros_bgp_route(), _bgp_route()) == []
    assert diff(_sros_bgp_route(med=10), _bgp_route(metric=10)) == []
    assert diff(_sros_bgp_route(med=10), _bgp_route(metric=50)) == [("med", 1.0)]


def test_validate_bgp_rib_routes_skips_uncollected_vprn_ribs() -> None:
    # Only the Base BGP RIB is collected, so Batfish's VPRN BGP routes have
    # nothing to be compared with.
    vprn = _bgp_route(vrf="RED")
    assert SrosValidator._validate_bgp_rib_routes([], [vprn]) == {}
    # A Base route the device does not have is still reported.
    assert SrosValidator._validate_bgp_rib_routes([], [vprn, _bgp_route()]) != {}


# --- BGP sessions ----------------------------------------------------------------

_BASE_NEIGHBORS = SrosValidator.BGP_NEIGHBOR_FILENAME
_RED_NEIGHBORS = "info_json_state_service_vprn_RED_bgp_neighbor.txt"


def _neighbor_json(state: str) -> str:
    return (
        '{"nokia-state:neighbor": [{"ip-address": "10.0.0.1", '
        f'"statistics": {{"session-state": "{state}"}}}}]}}'
    )


def _session(vrf: str, established: bool) -> BgpSessionState:
    return BgpSessionState(vrf=vrf, remote_ip="10.0.0.1", established=established)


@pytest.mark.parametrize(
    "filename,vrf", [(_BASE_NEIGHBORS, "default"), (_RED_NEIGHBORS, "RED")]
)
@pytest.mark.parametrize("state", ["Established", "Active"])
def test_validate_bgp_sessions(tmp_path, filename: str, vrf: str, state: str) -> None:
    (tmp_path / filename).write_text(_neighbor_json(state))
    validator = SrosValidator(tmp_path)
    up = state == "Established"

    assert validator.validate_bgp_sessions([_session(vrf, up)]) == {}
    assert list(validator.validate_bgp_sessions([_session(vrf, not up)]) or {}) == [
        f"BGP session in VRF {vrf} to 10.0.0.1"
    ]


def test_validate_bgp_sessions_uncollected_vprn(tmp_path) -> None:
    (tmp_path / _BASE_NEIGHBORS).write_text("{\n}\n")
    validator = SrosValidator(tmp_path)

    assert validator.validate_bgp_sessions([_session("RED", True)]) == {}
    # The Base file was collected, so a session only Batfish has there fails.
    assert validator.validate_bgp_sessions([_session("default", True)])


def test_validate_bgp_sessions_no_neighbor_file(tmp_path) -> None:
    assert SrosValidator(tmp_path).validate_bgp_sessions([]) is None


# --- interface admin state ------------------------------------------------------


@pytest.mark.parametrize("device_admin_up", [True, False])
def test_interface_admin_state_differs(device_admin_up: bool) -> None:
    # Down on both sides, so `active` agrees.
    diff = SrosValidator._compare_interface(
        _sros_iface(oper_up=False, admin_up=device_admin_up),
        _iface_props(active=False, admin_up=not device_admin_up),
    )
    assert diff == {
        "admin_up": f"Batfish: {not device_admin_up}, device: {device_admin_up}"
    }


@pytest.mark.parametrize("batfish_admin_up", [True, False])
def test_interface_admin_state_unknown(batfish_admin_up: bool) -> None:
    diff = SrosValidator._compare_interface(
        _sros_iface(admin_up=None), _iface_props(admin_up=batfish_admin_up)
    )
    assert diff == {}


def test_parsed_interfaces_admin_state() -> None:
    lab = Path(__file__).resolve().parents[3] / "snapshots"
    validator = SrosValidator(lab / "sros_interface_admin_down" / "show" / "r1")
    assert {i.name: i.admin_up for i in validator._parse_interfaces()} == {
        "down": False,
        "system": True,
        "up": True,
    }
    # `show router interface` lists only the Base router's interfaces.
    validator = SrosValidator(lab / "sros_vprn" / "show" / "r1")
    vprn = [i for i in validator._parse_interfaces() if "." in i.name]
    assert vprn
    assert [i.admin_up for i in vprn] == [None] * len(vprn)
