"""Parsers for EOS VXLAN state: `show vxlan vni | json` (each VNI's VLAN) and
`show vxlan flood vtep | json` (the remote VTEPs each VLAN floods BUM
traffic to by head-end replication)."""

import json
from typing import Any


def parse_show_vxlan_vni_json(text: str) -> dict[int, int]:
    """The VLAN of each L2 VNI bound to a VXLAN interface, keyed by VNI.

    A VNI bound to a VRF (an L3 VNI, `vniBindingsToVrf`) is not included.
    A node with no VXLAN interface prints an empty `vxlanIntfs`.
    """
    json_obj: dict[str, Any] = json.loads(text)
    vnis: dict[int, int] = {}
    for intf in json_obj["vxlanIntfs"].values():
        for vni, binding in intf["vniBindings"].items():
            vnis[int(vni)] = int(binding["vlan"])
    return vnis


def parse_show_vxlan_flood_vtep_json(text: str) -> dict[int, frozenset[str]]:
    """The remote VTEPs each VLAN floods to, keyed by VLAN.

    EOS lists only VLANs that flood to at least one VTEP: a VLAN it does not
    list floods to none.
    """
    json_obj: dict[str, Any] = json.loads(text)
    return {
        int(vlan): frozenset(entry["vteps"])
        for vlan, entry in json_obj["floodMap"].items()
    }
