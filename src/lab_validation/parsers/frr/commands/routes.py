import json
from collections.abc import Sequence
from typing import Any

import attr

from ...common.utils import loads_multi_json
from ..models.routes import FrrIpRoute


def parse_show_ip_route_vrf_all_json(text: str) -> Sequence[FrrIpRoute]:
    multi_json_obj = loads_multi_json(text)
    routes: list[FrrIpRoute] = []

    for json_obj in multi_json_obj:
        for route_key, route_json in json_obj.items():
            for route in route_json:
                routes += _get_route(route)
    return routes


def parse_show_ip_route_vrf_all_json_by_vrf(text: str) -> Sequence[FrrIpRoute]:
    """Parse FRR 8+ 'show ip route vrf all json', which nests prefixes by VRF name.

    Returned routes carry the VRF name, not the VRF id.
    """
    routes: list[FrrIpRoute] = []
    for vrf_name, vrf_routes in json.loads(text).items():
        for route_json in vrf_routes.values():
            for route in route_json:
                routes += [attr.evolve(r, vrf=vrf_name) for r in _get_route(route)]
    return routes


def _get_route(route_json: dict[Any, Any]) -> list[FrrIpRoute]:
    assert_list = ["prefix", "nexthops", "protocol"]
    assert all(item in route_json for item in assert_list)
    route: list[FrrIpRoute] = []
    for i in range(len(route_json["nexthops"])):
        # A recursive next hop is followed by the next hops that resolve it,
        # marked "resolver". Those say how the route is forwarded, not a
        # separate next hop of the route.
        if route_json["nexthops"][i].get("resolver", False):
            continue
        route += [
            FrrIpRoute(
                # We only have `vrf-id` available, We will do mapping in validation.
                vrf=route_json.get("vrfId"),
                # Cumulus escapes prefixes in json output, so 10.0.0.0/8 -> 10.0.0.0\\/8
                network=route_json["prefix"].replace(r"\/", "/"),
                next_hop_int=route_json["nexthops"][i].get("interfaceName"),
                next_hop_ip=route_json["nexthops"][i].get("ip"),
                protocol=route_json["protocol"],
                admin_distance=route_json.get("distance", 0),
                metric=route_json.get("metric", 0),
                active=route_json.get("selected", False),
                blackhole=route_json["nexthops"][i].get("blackhole", False),
            )
        ]
    return route
