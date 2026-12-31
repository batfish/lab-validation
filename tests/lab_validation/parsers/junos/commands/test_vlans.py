import json

from lab_validation.parsers.junos.commands.vlans import (
    parse_show_bridge_domain_json,
    parse_show_vlans_json,
    parse_show_vlans_names_json,
)
from lab_validation.parsers.junos.models.vlans import JunosVlan, JunosVlanName


def _data(value: str | None) -> list[dict]:
    return [{"data": [None] if value is None else value}]


def test_parse_show_bridge_domain_json() -> None:
    def domain(instance: str, vlan: str, *interfaces: str) -> dict:
        return {
            "l2rtb-name": _data(instance),
            "l2rtb-bridging-domain": _data(f"BD{vlan}"),
            "l2rtb-bridge-vlan": _data(vlan),
            "l2rtb-interface-name": [{"data": i} for i in interfaces],
        }

    text = json.dumps(
        {
            "l2ald-bridge-instance-information": [
                {
                    "l2ald-bridge-instance-group": [
                        domain("VS1", "10", "ge-0/0/3.0"),
                        domain("default-switch", "10", "ge-0/0/0.0", "ge-0/0/1.0"),
                    ]
                }
            ]
        }
    )
    assert parse_show_bridge_domain_json(text) == [
        JunosVlan("VS1", 10, frozenset({"ge-0/0/3.0"})),
        JunosVlan("default-switch", 10, frozenset({"ge-0/0/0.0", "ge-0/0/1.0"})),
    ]


def test_parse_show_bridge_domain_json_none_configured() -> None:
    text = json.dumps(
        {
            "l2ald-bridge-instance-information": [
                {"attributes": {"junos:style": "brief"}}
            ]
        }
    )
    assert parse_show_bridge_domain_json(text) == []


def test_parse_show_vlans_json() -> None:
    def vlan(instance: str, tag: str, *interfaces: str | None) -> dict:
        return {
            "l2ng-l2rtb-name": _data(instance),
            "l2ng-l2rtb-vlan-name": _data(f"v{tag}"),
            "l2ng-l2rtb-vlan-tag": _data(tag),
            "l2ng-l2rtb-vlan-member": [
                {"l2ng-l2rtb-vlan-member-interface": _data(i)} for i in interfaces
            ],
        }

    text = json.dumps(
        {
            "l2ng-l2ald-vlan-instance-information": [
                {
                    "l2ng-l2ald-vlan-instance-group": [
                        # "*" marks a port that is up.
                        vlan("MV", "40", "ge-0/0/4.0*", "ge-0/0/5.0"),
                        vlan("default-switch", "50", None),
                    ]
                }
            ]
        }
    )
    assert parse_show_vlans_json(text) == [
        JunosVlan("MV", 40, frozenset({"ge-0/0/4.0", "ge-0/0/5.0"})),
        JunosVlan("default-switch", 50, frozenset()),
    ]


def test_parse_show_vlans_names_json() -> None:
    def vlan(instance: str, name: str, *interfaces: str | None) -> dict:
        return {
            "l2ng-l2rtb-name": _data(instance),
            "l2ng-l2rtb-vlan-name": _data(name),
            "l2ng-l2rtb-vlan-tag": _data("900"),
            "l2ng-l2rtb-vlan-member": [
                {"l2ng-l2rtb-vlan-member-interface": _data(i)} for i in interfaces
            ],
        }

    text = json.dumps(
        {
            "l2ng-l2ald-vlan-instance-information": [
                {
                    "l2ng-l2ald-vlan-instance-group": [
                        vlan("MACVRF", "V900", "ge-0/0/0.0*", "ge-0/0/1.0"),
                        vlan("default-switch", "default", None),
                    ]
                }
            ]
        }
    )
    assert parse_show_vlans_names_json(text) == [
        JunosVlanName("MACVRF", "V900", frozenset({"ge-0/0/0.0", "ge-0/0/1.0"})),
        JunosVlanName("default-switch", "default", frozenset()),
    ]
