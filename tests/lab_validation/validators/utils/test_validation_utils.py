import math
from typing import Any

import pytest
from pybatfish.datamodel import NextHopInterface, NextHopIp

from lab_validation.parsers.ios.models.routes import IosIpRoute
from lab_validation.validators.batfish_models.routes import MainRibRoute
from lab_validation.validators.IosValidator import IosValidator
from lab_validation.validators.utils.validation_utils import (
    check_failures,
    match_pairs,
    matched_pairs_to_failures,
)
from lab_validation.validators.vendor_validator import ValidationError


def test_match_pairs_same_count() -> None:
    left = [
        IosIpRoute(
            network="1.1.1.0/24",
            protocol="bgp",
            next_hop_ip="3.4.5.6",
            next_hop_int="iface2",
            metric=0,
            admin=1,
            vrf="vrf",
        ),
        IosIpRoute(
            network="2.2.2.0/24",
            protocol="bgp",
            next_hop_ip="6.5.4.3",
            next_hop_int="iface1",
            metric=2,
            admin=3,
            vrf="vrf",
        ),
    ]

    right = [
        MainRibRoute(
            vrf="vrf",
            network="2.2.2.0/24",
            next_hop=NextHopInterface(interface="iface1", ip="6.5.4.3"),
            protocol="bgp",
            tag=None,
            metric=1,
            admin=1,
        ),
        MainRibRoute(
            vrf="vrf",
            network="3.3.3.0/24",
            next_hop=NextHopInterface(interface="iface2", ip="2.3.5.6"),
            protocol="static",
            tag=None,
            metric=4,
            admin=3,
        ),
    ]
    matched_pairs = match_pairs(left, right, IosValidator._diff_routes_cost)
    assert matched_pairs == [
        (left[0], None, [("unmatched", math.inf)]),
        (left[1], right[0], [("metric", 1.0), ("admin", 1.0)]),
        (None, right[1], [("unmatched", math.inf)]),
    ]


def test_match_pairs_more_in_left() -> None:
    left = [
        IosIpRoute(
            network="1.1.1.0/24",
            protocol="bgp",
            next_hop_ip="3.4.5.6",
            next_hop_int="iface2",
            metric=0,
            admin=1,
            vrf="vrf",
        ),
        IosIpRoute(
            network="1.1.1.0/24",
            protocol="bgp",
            next_hop_ip="6.5.4.3",
            next_hop_int="iface1",
            metric=1,
            admin=2,
            vrf="vrf",
        ),
    ]

    right = [
        MainRibRoute(
            vrf="vrf",
            network="1.1.1.0/24",
            next_hop=NextHopInterface(interface="iface1", ip="6.5.4.3"),
            protocol="bgp",
            tag=None,
            metric=0,
            admin=1,
        )
    ]
    matched_pairs = match_pairs(left, right, IosValidator._diff_routes_cost)

    assert matched_pairs == [
        (
            left[0],
            right[0],
            [("next_hop_int", 1.0), ("next_hop_ip", 1.0)],
        ),  # cost 2 (for next hop IP and interface)
        (left[1], None, [("unmatched", math.inf)]),
    ]


def _equal_cost(left: str, right: str) -> list[tuple[str, float]]:
    return [] if left == right else [("value", 1.0)]


@pytest.mark.parametrize(
    "left, right, expected",
    [
        (["a", "a"], ["a"], [("a", "a"), ("a", None)]),
        (["a"], ["a", "a"], [("a", "a"), (None, "a")]),
        (["a", "a"], ["a", "a"], [("a", "a"), ("a", "a")]),
    ],
)
def test_match_pairs_equal_elements(
    left: list[str],
    right: list[str],
    expected: list[tuple[str | None, str | None]],
) -> None:
    assert [(l, r) for l, r, _ in match_pairs(left, right, _equal_cost)] == expected


def test_match_pairs_duplicate_route_in_different_vrf() -> None:
    left = [
        IosIpRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop_ip="10.34.31.2",
            next_hop_int=None,
            metric=0,
            admin=20,
            vrf="d1_ce",
        ),
        IosIpRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop_ip="10.34.31.2",
            next_hop_int=None,
            metric=0,
            admin=20,
            vrf="d2_ce",
        ),
        IosIpRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop_ip="10.34.31.2",
            next_hop_int=None,
            metric=0,
            admin=20,
            vrf="d4_shared",
        ),
    ]

    right = [
        MainRibRoute(
            vrf="d4_shared",
            network="192.168.122.0/24",
            next_hop=NextHopIp(ip="10.34.31.2"),
            protocol="bgp",
            tag=None,
            metric=0,
            admin=20,
        ),
        MainRibRoute(
            vrf="d2_ce",
            network="192.168.122.0/24",
            next_hop=NextHopIp(ip="10.34.31.3"),
            protocol="bgp",
            tag=None,
            metric=0,
            admin=20,
        ),
        MainRibRoute(
            vrf="d1_ce",
            network="192.168.122.0/24",
            next_hop=NextHopIp(ip="10.34.31.3"),
            protocol="bgp",
            tag=None,
            metric=0,
            admin=20,
        ),
    ]

    matched_pairs = match_pairs(left, right, IosValidator._diff_routes_cost)
    assert matched_pairs == [
        (left[2], right[0], []),
        (left[0], right[2], [("next_hop_ip", 1.0)]),
        (left[1], right[1], [("next_hop_ip", 1.0)]),
    ]


def test_matched_routes_to_failures() -> None:
    ios_route1 = IosIpRoute(
        network="2.2.2.0/24",
        protocol="bgp",
        next_hop_ip="1.2.3.4",
        next_hop_int="iface1",  # will be ignored
        admin=1,
        metric=0,
        vrf="vrf",
    )
    batfish_route1 = MainRibRoute(
        vrf="vrf",
        network="2.2.2.0/24",
        next_hop=NextHopIp(ip="1.2.3.4"),
        protocol="bgp",
        tag=None,
        metric=0,
        admin=1,
    )
    ios_route2 = IosIpRoute(
        network="1.1.1.0/24",
        protocol="bgp",
        next_hop_ip="1.2.3.4",
        next_hop_int="iface1",  # will be ignored
        admin=1,
        metric=0,
        vrf="vrf",
    )
    batfish_route2 = (
        MainRibRoute(
            vrf="vrf",
            network="2.2.2.0/24",
            next_hop=NextHopIp(ip="1.2.3.4"),
            protocol="connected",
            tag=None,
            metric=0,
            admin=1,
        ),
    )
    matched_routes: list[tuple[IosIpRoute | None, MainRibRoute | None, Any]] = [
        (ios_route1, batfish_route1, [("next_hop_ip", 1.0)]),
        (ios_route2, None, [("unmatched", math.inf)]),
        (
            None,
            batfish_route2,
            math.inf,
        ),
        (batfish_route1, batfish_route1, []),
        (batfish_route2, batfish_route2, []),
    ]

    failures = matched_pairs_to_failures(matched_routes)
    assert failures == {
        f"Device: {ios_route1}": f"Batfish: {batfish_route1}\ndiffers: next_hop_ip",
        f"Device only: {ios_route2}": "",
        f"Batfish only: {batfish_route2}": "",
    }


def test_matched_pairs_to_failures_batfish_is_left() -> None:
    matched = [
        ("bf1", "dev1", [("metric", 1.0), ("admin", 2.0)]),
        ("bf2", None, [("unmatched", math.inf)]),
        (None, "dev3", [("unmatched", math.inf)]),
    ]
    assert matched_pairs_to_failures(matched, batfish_is_left=True) == {
        "Device: dev1": "Batfish: bf1\ndiffers: metric, admin",
        "Batfish only: bf2": "",
        "Device only: dev3": "",
    }


def test_check_failures_passes_without_failures() -> None:
    check_failures({})


def test_check_failures_puts_every_failure_in_the_message() -> None:
    long_route = "x" * 1000
    failures: dict[object, object] = {
        "Device: dev1": "Batfish: bf1\ndiffers: admin",
        f"Device only: {long_route}": "",
        ("rd", "prefix"): "Batfish is missing the route",
        "Ethernet1": {"mtu": "device 1500, batfish 9000", "speed": "differs"},
        "ACL": ["first", "second"],
    }
    with pytest.raises(ValidationError) as e:
        check_failures(failures)
    assert str(e.value) == "\n".join(
        [
            "Device: dev1",
            "    Batfish: bf1",
            "    differs: admin",
            f"Device only: {long_route}",
            "('rd', 'prefix')",
            "    Batfish is missing the route",
            "Ethernet1",
            "    mtu: device 1500, batfish 9000",
            "    speed: differs",
            "ACL",
            "    first",
            "    second",
        ]
    )
    assert e.value.failures == [
        "Device: dev1\n    Batfish: bf1\n    differs: admin",
        f"Device only: {long_route}",
        "('rd', 'prefix')\n    Batfish is missing the route",
        "Ethernet1\n    mtu: device 1500, batfish 9000",
        "Ethernet1\n    speed: differs",
        "ACL\n    first",
        "ACL\n    second",
    ]


def test_check_failures_keeps_a_key_with_an_empty_detail() -> None:
    with pytest.raises(ValidationError) as e:
        check_failures({"vni": []})
    assert e.value.failures == ["vni"]


def test_validation_error_without_failures_is_one_failure() -> None:
    assert ValidationError("a\nb").failures == ["a\nb"]


def test_match_pairs_perfectly_match_right() -> None:
    left = [
        IosIpRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop_ip="10.34.31.2",
            next_hop_int=None,
            metric=0,
            admin=20,
            vrf="vrf",
        ),
        IosIpRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop_ip="10.34.31.2",
            next_hop_int=None,
            metric=100,
            admin=20,
            vrf="vrf",
        ),
    ]

    right = [
        MainRibRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop=NextHopIp(ip="10.34.31.2"),
            metric=100,
            admin=20,
            vrf="vrf",
            tag=None,
        ),
        MainRibRoute(
            network="192.168.122.0/24",
            protocol="bgp",
            next_hop=NextHopIp(ip="10.34.31.2"),
            metric=1000,
            admin=20,
            vrf="vrf",
            tag=None,
        ),
    ]

    matched_pairs = match_pairs(left, right, IosValidator._diff_routes_cost)
    # right[0] should get its perfect match even though it is the best match for left[0]
    assert matched_pairs == [
        (left[1], right[0], []),
        (left[0], right[1], [("metric", 1.0)]),
    ]


if __name__ == "__main__":
    test_match_pairs_perfectly_match_right()
