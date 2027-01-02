"""Parser for FRR "show evpn vni json"."""

import json

from ..models.evpn_vni import FrrEvpnVni


def parse_show_evpn_vni_json(text: str) -> list[FrrEvpnVni]:
    """Returns every VNI, none when EVPN is off."""
    return [
        FrrEvpnVni(
            vni=v["vni"],
            vni_type=v["type"],
            # zebra prints the string "None" for an L3 VNI with no device.
            vxlan_interface=None if v["vxlanIf"] == "None" else v["vxlanIf"],
            tenant_vrf=v["tenantVrf"],
            # Absent when there are none.
            remote_vteps=frozenset(v.get("remoteVteps", [])),
        )
        for v in json.loads(text).values()
    ]
