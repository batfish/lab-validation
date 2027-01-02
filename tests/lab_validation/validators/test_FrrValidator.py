import json
from pathlib import Path

import attr
import pytest
from pybatfish.datamodel.route import NextHop, NextHopDiscard, NextHopIp, NextHopVtep

from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.routes import EvpnRibRoute
from lab_validation.validators.batfish_models.vxlan import (
    EvpnL3Vni,
    VxlanVniProperties,
)
from lab_validation.validators.FrrValidator import FrrValidator


def test_host_only_interfaces_are_not_compared(tmp_path: Path) -> None:
    """The management port and pimd's register interfaces are not configured."""
    blocks = [
        f"Interface {name} is up, line protocol is up\n"
        "  index 1 metric 0 mtu 1500 speed 0 txqlen 0\n"
        for name in ("eth0", "pimreg", "pim6reg")
    ]
    (tmp_path / FrrValidator.SHOW_INTERFACES_FILENAME_TXT).write_text("".join(blocks))

    assert FrrValidator(tmp_path).validate_interface_properties([], set()) == {}


def test_bgp_sessions_are_compared(tmp_path: Path) -> None:
    peers = {
        "10.0.0.1": {"state": "Established"},
        "10.0.0.2": {"state": "Connect"},
    }
    (tmp_path / FrrValidator.SHOW_BGP_SUMMARY_FILENAME_TXT).write_text(
        json.dumps({"default": {"ipv4Unicast": {"peers": peers}}})
    )
    batfish = [
        BgpSessionState(vrf="default", remote_ip="10.0.0.1", established=True),
        BgpSessionState(vrf="default", remote_ip="10.0.0.2", established=True),
    ]

    assert FrrValidator(tmp_path).validate_bgp_sessions(batfish) == {
        "BGP session in VRF default to 10.0.0.2": (
            "device: not established, Batfish: established"
        )
    }


@pytest.mark.parametrize("output", [None, "bgpd is not running\n"])
def test_bgp_sessions_unknown_without_bgpd(tmp_path: Path, output: str | None) -> None:
    if output is not None:
        (tmp_path / FrrValidator.SHOW_BGP_SUMMARY_FILENAME_TXT).write_text(output)

    assert FrrValidator(tmp_path).validate_bgp_sessions([]) is None


_EVPN_TABLE = """\
   Network          Next Hop            Metric LocPrf Weight Path
                    Extended Community
Route Distinguisher: 10.255.0.1:4
 *>  [5]:[0]:[26]:[192.0.2.0] RD 10.255.0.1:4
                    10.255.0.1              50             0 65101 65101 ?
                    RT:65101:999 RT:65101:104001 ET:8 Rmac:4a:1f:f0:68:19:c0
Route Distinguisher: 10.255.0.2:2
 *>  [5]:[0]:[26]:[198.51.100.0] RD 10.255.0.2:2
                    10.255.0.2               0         32768 ?
                    ET:8 RT:65102:104001 Rmac:56:db:b3:7a:56:c5

Displayed 2 prefixes (2 paths) (of requested type)
"""


def _evpn_route(
    network: str,
    rd: str,
    next_hop: NextHop,
    as_path: str,
    metric: int,
    communities: list[str],
) -> EvpnRibRoute:
    return EvpnRibRoute(
        vrf="default",
        network=network,
        route_distinguisher=rd,
        next_hop=next_hop,
        protocol="bgp",
        as_path=as_path,
        metric=metric,
        local_preference=100,
        communities=communities,
        origin_protocol=None,
        origin_type="incomplete",
        tag=None,
    )


def _batfish_evpn_routes() -> list[EvpnRibRoute]:
    return [
        _evpn_route(
            "192.0.2.0/26",
            "10.255.0.1:0",
            NextHopVtep(104001, "10.255.0.1"),
            "65101 65101",
            50,
            ["65101:10", "2:65101:999", "2:65101:104001"],
        ),
        _evpn_route(
            "198.51.100.0/26",
            "10.255.0.2:0",
            NextHopDiscard(),
            "",
            0,
            ["2:65102:104001"],
        ),
    ]


def _evpn_validator(device_path: Path) -> FrrValidator:
    (device_path / FrrValidator.SHOW_EVPN_TYPE5_FILENAME_TXT).write_text(_EVPN_TABLE)
    return FrrValidator(device_path)


def test_evpn_type5_routes_match(tmp_path: Path) -> None:
    """The route distinguisher's index and standard communities are ignored."""
    validator = _evpn_validator(tmp_path)

    assert validator.validate_evpn_rib_routes(_batfish_evpn_routes()) == {}


def test_evpn_type5_route_differences(tmp_path: Path) -> None:
    received, local = _batfish_evpn_routes()
    received = attr.evolve(
        received,
        next_hop=NextHopVtep(104001, "10.255.0.9"),
        communities=["2:65101:104001"],
    )

    failures = _evpn_validator(tmp_path).validate_evpn_rib_routes([received])

    assert failures is not None
    assert [v.splitlines()[-1] for v in failures.values() if v] == [
        "differs: route_targets, next_hop"
    ]
    assert [k for k, v in failures.items() if not v] == [
        f"Device only: {k}"
        for k in [
            "FrrEvpnType5Route(route_distinguisher='10.255.0.2:2', "
            "network='198.51.100.0/26', is_valid=True, is_bestpath=True, "
            "is_multipath=False, is_internal=False, next_hop_ip='10.255.0.2', "
            "metric=0, local_preference=None, weight=32768, as_path=(), "
            "origin_type='incomplete', route_targets=frozenset({'65102:104001'}))"
        ]
    ]


def test_evpn_type5_route_only_in_batfish(tmp_path: Path) -> None:
    received, local = _batfish_evpn_routes()
    extra = attr.evolve(local, network="203.0.113.0/26")

    failures = _evpn_validator(tmp_path).validate_evpn_rib_routes(
        [received, local, extra]
    )

    assert failures == {f"Batfish only: {extra}": ""}


def test_evpn_routes_not_compared_without_device_data(tmp_path: Path) -> None:
    routes = _batfish_evpn_routes()

    assert FrrValidator(tmp_path).validate_evpn_rib_routes(routes) is None


_EVPN_TYPE3_TABLE = """\
BGP table version is 1, local router ID is 10.255.0.2
EVPN type-3 prefix: [3]:[EthTag]:[IPlen]:[OrigIP]

   Network          Next Hop            Metric LocPrf Weight Path
                    Extended Community
Route Distinguisher: 10.255.0.1:3
 *>  [3]:[0]:[32]:[10.255.0.1] RD 10.255.0.1:3
                    10.255.0.1                             0 65101 i
                    RT:65101:10100 ET:8
Route Distinguisher: 10.255.0.2:3
 *>  [3]:[0]:[32]:[10.255.0.2] RD 10.255.0.2:3
                    10.255.0.2                         32768 i
                    ET:8 RT:65102:10100

Displayed 2 prefixes (2 paths) (of requested type)
"""


def _batfish_evpn_type3_routes(received_next_hop: NextHop) -> list[EvpnRibRoute]:
    return [
        attr.evolve(
            _evpn_route(
                "10.255.0.1/32",
                "10.255.0.1:0",
                received_next_hop,
                "65101",
                0,
                ["2:65101:10100"],
            ),
            origin_type="igp",
        ),
        attr.evolve(
            _evpn_route(
                "10.255.0.2/32",
                "10.255.0.2:0",
                NextHopDiscard(),
                "",
                0,
                ["2:65102:10100"],
            ),
            origin_type="igp",
        ),
    ]


def test_evpn_type3_routes_compared_with_type5(tmp_path: Path) -> None:
    """Type-3 routes are compared with Batfish's, beside the type-5 routes, by
    originator. Batfish may give a received one an IP next hop."""
    validator = _evpn_validator(tmp_path)
    (tmp_path / FrrValidator.SHOW_EVPN_TYPE3_FILENAME_TXT).write_text(_EVPN_TYPE3_TABLE)
    routes = _batfish_evpn_routes() + _batfish_evpn_type3_routes(
        NextHopIp("10.255.0.1")
    )

    assert validator.validate_evpn_rib_routes(routes) == {}


def test_evpn_type3_route_differences(tmp_path: Path) -> None:
    (tmp_path / FrrValidator.SHOW_EVPN_TYPE3_FILENAME_TXT).write_text(_EVPN_TYPE3_TABLE)
    received, local = _batfish_evpn_type3_routes(NextHopIp("10.0.12.0"))

    failures = FrrValidator(tmp_path).validate_evpn_rib_routes([received])

    assert failures is not None
    assert [v.splitlines()[-1] for v in failures.values() if v] == ["differs: next_hop"]
    assert [k for k, v in failures.items() if not v] == [
        "Device only: FrrEvpnType3Route(route_distinguisher='10.255.0.2:3', "
        "network='10.255.0.2/32', is_valid=True, is_bestpath=True, "
        "is_multipath=False, is_internal=False, next_hop_ip='10.255.0.2', "
        "metric=0, local_preference=None, weight=32768, as_path=(), "
        "origin_type='igp', route_targets=frozenset({'65102:10100'}))"
    ]


def _write_evpn_vnis(device_path: Path, *vnis: dict) -> None:
    (device_path / FrrValidator.SHOW_EVPN_VNI_FILENAME_TXT).write_text(
        json.dumps({str(v["vni"]): v for v in vnis})
    )


def _device_l2_vni(vni: int, *remote_vteps: str) -> dict:
    result = {
        "vni": vni,
        "type": "L2",
        "vxlanIf": f"vxlan{vni}",
        "numRemoteVteps": len(remote_vteps),
        "tenantVrf": "default",
        "vlan": 100,
    }
    if remote_vteps:
        result["remoteVteps"] = list(remote_vteps)
    return result


def _device_l3_vni(vni: int, vrf: str, vxlan_if: str) -> dict:
    return {
        "vni": vni,
        "type": "L3",
        "vxlanIf": vxlan_if,
        "numRemoteVteps": "n/a",
        "tenantVrf": vrf,
        "vlan": 4001,
    }


def _batfish_l2_vni(
    vni: int, flood_list: set[str] | None, multicast_group: str | None = None
) -> VxlanVniProperties:
    return VxlanVniProperties(
        node="r1",
        vrf="default",
        vni=vni,
        vlan=100,
        local_vtep_ip="10.255.0.1",
        multicast_group=multicast_group,
        vtep_flood_list=None if flood_list is None else frozenset(flood_list),
    )


def test_vxlan_vni_properties_match(tmp_path: Path) -> None:
    _write_evpn_vnis(
        tmp_path,
        _device_l2_vni(10100, "10.255.0.2"),
        _device_l2_vni(10200),
        _device_l3_vni(104001, "BLUE", "vxlan104001"),
    )
    batfish = [_batfish_l2_vni(10100, {"10.255.0.2"}), _batfish_l2_vni(10200, set())]

    assert FrrValidator(tmp_path).validate_vxlan_vni_properties(batfish) == {}


def test_vxlan_vni_properties_differences(tmp_path: Path) -> None:
    _write_evpn_vnis(
        tmp_path,
        _device_l2_vni(10100, "10.255.0.2"),
        _device_l2_vni(10200),
        _device_l2_vni(10300, "10.255.0.2"),
    )
    batfish = [
        _batfish_l2_vni(10100, {"10.255.0.3"}),
        _batfish_l2_vni(10300, None, "239.1.1.1"),
        _batfish_l2_vni(10400, set()),
    ]

    assert FrrValidator(tmp_path).validate_vxlan_vni_properties(batfish) == {
        10100: {
            "vtep_flood_list": {"device": ["10.255.0.2"], "batfish": ["10.255.0.3"]}
        },
        10200: "VNI missing in Batfish",
        10300: {
            "vtep_flood_list": {
                "device": ["10.255.0.2"],
                "batfish": "multicast group 239.1.1.1",
            }
        },
        10400: {"device": "not an L2 VNI", "batfish": "L2 VNI"},
    }


def test_vxlan_l3_vnis_match(tmp_path: Path) -> None:
    """An L3 VNI without a VXLAN device is not compared."""
    _write_evpn_vnis(
        tmp_path,
        _device_l3_vni(104001, "BLUE", "vxlan104001"),
        _device_l3_vni(104002, "RED", "None"),
    )
    batfish = [EvpnL3Vni(node="r1", vrf="BLUE", vni=104001)]

    assert FrrValidator(tmp_path).validate_vxlan_l3_vnis(batfish) == {}


def test_vxlan_l3_vnis_differences(tmp_path: Path) -> None:
    _write_evpn_vnis(
        tmp_path,
        _device_l3_vni(104001, "BLUE", "vxlan104001"),
        _device_l3_vni(104002, "RED", "vxlan104002"),
    )
    batfish = [EvpnL3Vni(node="r1", vrf="GREEN", vni=104001)]

    assert FrrValidator(tmp_path).validate_vxlan_l3_vnis(batfish) == {
        104001: {"vrf": {"device": "BLUE", "batfish": "GREEN"}},
        104002: "VNI missing in Batfish",
    }


def test_vxlan_vnis_not_collected(tmp_path: Path) -> None:
    validator = FrrValidator(tmp_path)

    assert validator.validate_vxlan_vni_properties([]) is None
    assert validator.validate_vxlan_l3_vnis([]) is None


def test_vxlan_vnis_none_of_the_type(tmp_path: Path) -> None:
    """With no VNI of a type, there is nothing to compare for it."""
    validator = FrrValidator(tmp_path)
    _write_evpn_vnis(tmp_path, _device_l3_vni(104001, "BLUE", "None"))

    assert validator.validate_vxlan_vni_properties([]) is None
    assert validator.validate_vxlan_l3_vnis([]) is None
