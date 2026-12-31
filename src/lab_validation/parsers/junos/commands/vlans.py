"""Parsers for the ports of each VLAN.

vJunos-router lists them in `show bridge domain` and vJunos-switch in
`show vlans`. Neither lists a trunk under its native VLAN, unless the
trunk's VLAN list has it too.
"""

import json
from collections.abc import Sequence

from ..models.vlans import JunosVlan, JunosVlanName
from .utils import remove_unused_lines


def parse_show_bridge_domain_json(text: str) -> Sequence[JunosVlan]:
    """Parse `show bridge domain | display json`."""
    info = json.loads(remove_unused_lines(text))["l2ald-bridge-instance-information"]
    return [
        JunosVlan(
            instance=domain["l2rtb-name"][0]["data"],
            vlan_id=int(domain["l2rtb-bridge-vlan"][0]["data"]),
            interfaces=_interfaces(domain.get("l2rtb-interface-name", [])),
        )
        # There is no group when no bridge domain is configured.
        for domain in info[0].get("l2ald-bridge-instance-group", [])
        # A domain can be configured without a VLAN ID.
        if domain.get("l2rtb-bridge-vlan", [{}])[0].get("data", "").isdigit()
    ]


def parse_show_vlans_json(text: str) -> Sequence[JunosVlan]:
    """Parse `show vlans | display json`."""
    info = json.loads(remove_unused_lines(text))["l2ng-l2ald-vlan-instance-information"]
    return [
        JunosVlan(
            instance=vlan["l2ng-l2rtb-name"][0]["data"],
            vlan_id=int(vlan["l2ng-l2rtb-vlan-tag"][0]["data"]),
            interfaces=_interfaces(
                [
                    name
                    for member in vlan["l2ng-l2rtb-vlan-member"]
                    for name in member["l2ng-l2rtb-vlan-member-interface"]
                ]
            ),
        )
        for vlan in info[0].get("l2ng-l2ald-vlan-instance-group", [])
    ]


def parse_show_vlans_names_json(text: str) -> Sequence[JunosVlanName]:
    """Parse `show vlans | display json` for the name of each VLAN, including
    the VLANs of mac-vrf and virtual-switch instances."""
    info = json.loads(remove_unused_lines(text))["l2ng-l2ald-vlan-instance-information"]
    return [
        JunosVlanName(
            instance=vlan["l2ng-l2rtb-name"][0]["data"],
            name=vlan["l2ng-l2rtb-vlan-name"][0]["data"],
            interfaces=_interfaces(
                [
                    name
                    for member in vlan["l2ng-l2rtb-vlan-member"]
                    for name in member["l2ng-l2rtb-vlan-member-interface"]
                ]
            ),
        )
        for vlan in info[0].get("l2ng-l2ald-vlan-instance-group", [])
    ]


def _interfaces(names: list[dict]) -> frozenset[str]:
    """The interface names, without the "*" that marks one that is up.

    A VLAN with no ports has one name, whose data is [null]."""
    return frozenset(
        n["data"].removesuffix("*") for n in names if isinstance(n["data"], str)
    )
