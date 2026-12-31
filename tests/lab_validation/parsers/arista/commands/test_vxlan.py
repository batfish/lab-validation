import pytest

from lab_validation.parsers.arista.commands.vxlan import (
    parse_show_vxlan_flood_vtep_json,
    parse_show_vxlan_vni_json,
)


def test_parse_show_vxlan_vni_json() -> None:
    text = """{
    "vxlanIntfs": {
        "Vxlan1": {
            "vniBindings": {
                "10010": {"vlan": 10, "dynamicVlan": false, "source": "static",
                          "interfaces": {"Vxlan1": {"dot1q": 10}}},
                "10020": {"vlan": 20, "dynamicVlan": false, "source": "static",
                          "interfaces": {"Vxlan1": {"dot1q": 20}}}
            },
            "vniBindingsToVrf": {}
        }
    }
}"""
    assert parse_show_vxlan_vni_json(text) == {10010: 10, 10020: 20}


def test_parse_show_vxlan_vni_json_no_vxlan() -> None:
    assert parse_show_vxlan_vni_json('{"vxlanIntfs": {}}') == {}


def test_parse_show_vxlan_vni_json_unexpected_shape() -> None:
    with pytest.raises(KeyError):
        parse_show_vxlan_vni_json("{}")


def test_parse_show_vxlan_flood_vtep_json() -> None:
    text = """{
    "floodMap": {
        "10": {"vteps": ["10.255.0.2"]},
        "20": {"vteps": ["10.255.0.3", "10.255.0.4"]}
    }
}"""
    assert parse_show_vxlan_flood_vtep_json(text) == {
        10: frozenset({"10.255.0.2"}),
        20: frozenset({"10.255.0.3", "10.255.0.4"}),
    }


def test_parse_show_vxlan_flood_vtep_json_empty() -> None:
    assert parse_show_vxlan_flood_vtep_json('{"floodMap": {}}') == {}
