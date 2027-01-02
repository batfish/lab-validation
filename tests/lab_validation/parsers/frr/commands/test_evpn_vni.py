import json

from lab_validation.parsers.frr.commands.evpn_vni import parse_show_evpn_vni_json
from lab_validation.parsers.frr.models.evpn_vni import FrrEvpnVni


def test_parse_show_evpn_vni_json() -> None:
    text = json.dumps(
        {
            "10100": {
                "vni": 10100,
                "type": "L2",
                "vxlanIf": "vxlan10100",
                "numMacs": 0,
                "numArpNd": 0,
                "numRemoteVteps": 1,
                "tenantVrf": "default",
                "vlan": 100,
                "remoteVteps": ["10.255.0.2"],
            },
            "10200": {
                "vni": 10200,
                "type": "L2",
                "vxlanIf": "vxlan10200",
                "numRemoteVteps": 0,
                "tenantVrf": "BLUE",
                "vlan": 200,
            },
            "104001": {
                "vni": 104001,
                "type": "L3",
                "vxlanIf": "None",
                "numMacs": 0,
                "numArpNd": 0,
                "numRemoteVteps": "n/a",
                "tenantVrf": "BLUE",
                "vlan": 0,
            },
        }
    )

    assert parse_show_evpn_vni_json(text) == [
        FrrEvpnVni(
            vni=10100,
            vni_type="L2",
            vxlan_interface="vxlan10100",
            tenant_vrf="default",
            remote_vteps=frozenset({"10.255.0.2"}),
        ),
        FrrEvpnVni(
            vni=10200,
            vni_type="L2",
            vxlan_interface="vxlan10200",
            tenant_vrf="BLUE",
            remote_vteps=frozenset(),
        ),
        FrrEvpnVni(
            vni=104001,
            vni_type="L3",
            vxlan_interface=None,
            tenant_vrf="BLUE",
            remote_vteps=frozenset(),
        ),
    ]


def test_parse_show_evpn_vni_json_without_evpn() -> None:
    assert parse_show_evpn_vni_json("{}\n") == []
