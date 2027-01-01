import math
from collections.abc import Sequence
from os import PathLike, path
from typing import AbstractSet, Any

from pybatfish.datamodel import (
    NextHop,
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVtep,
)

from lab_validation.parsers.frr.commands.bgp_routes import (
    parse_show_ip_bgp_vrf_all_json,
)
from lab_validation.parsers.frr.commands.interfaces import parse_show_interface
from lab_validation.parsers.frr.commands.routes import parse_show_ip_route_vrf_all_json
from lab_validation.parsers.frr.commands.vrf import get_show_vrf
from lab_validation.parsers.frr.models.interfaces import FrrInterface
from lab_validation.parsers.frr.models.routes import FrrBgpRoute, FrrIpRoute
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.runtime_data import (
    InterfaceRuntimeData,
    NodeRuntimeData,
)
from lab_validation.validators.utils.admin_states import compare_admin_state

from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import ValidationError, VendorValidator

# The bandwidth of a port that was never brought up: FRR shows the kernel's
# "unknown" speed, 2^32-1 Mbps.
UNKNOWN_SPEED_BANDWIDTH = 4294967295 * 1000000


class CumulusFrrValidator(VendorValidator):
    # Plain TEXT files
    SHOW_INTERFACES_FILENAME_TXT = "vtysh_-c_'show_interface_vrf_all'.txt"
    SHOW_VRF_FILENAME_TXT = "vtysh_-c_'show_vrf'.txt"
    SHOW_ROUTE_FILENAME_TXT = "vtysh_-c_'show_ip_route_vrf_all_json'.txt"
    SHOW_BGP_FILENAME_TXT = "vtysh_-c_'show_ip_bgp_vrf_all_json'.txt"

    # JSON files
    SHOW_ROUTE_FILENAME = "vtysh_-c_'show_ip_route_vrf_all_json'.json"

    def _first_file(self, json_filename: str, txt_filename: str) -> str:
        """Returns the name of the first file that exists."""
        filename = path.join(self.device_path, json_filename)
        return (
            filename
            if path.isfile(filename)
            else path.join(self.device_path, txt_filename)
        )

    def __init__(self, device_path: PathLike) -> None:
        self.device_path: PathLike = device_path
        self.vrf_mapping: dict = self._show_vrf()

    def _show_vrf(self) -> dict:
        show_vrf_path = path.join(
            self.device_path, CumulusFrrValidator.SHOW_VRF_FILENAME_TXT
        )

        if not path.isfile(show_vrf_path):
            return {}

        with open(show_vrf_path) as fp:
            vrf_text = fp.read()
            # Check if file is empty
            if not vrf_text:
                return {}
        return get_show_vrf(vrf_text)

    def get_runtime_data(self) -> NodeRuntimeData:
        interfaces = self._show_interfaces()
        return NodeRuntimeData(
            interfaces={
                iface.name: InterfaceRuntimeData(
                    bandwidth=iface.bandwidth, lineUp=iface.line, speed=None
                )
                for iface in interfaces
            }
        )

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        diffs = self._compare_all_interfaces(
            self._show_interfaces(), batfish_interfaces
        )
        return {kind: found for kind, found in diffs.items() if found}

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[str, str]:
        """Validating main RIB routes from all VRFs"""
        show_routes: Sequence[FrrIpRoute] = self._parse_routes()
        show_routes_updated: list[FrrIpRoute] = self._show_route_processed(show_routes)

        matched_routes = match_pairs(
            show_routes_updated,
            batfish_routes,
            CumulusFrrValidator._diff_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    def validate_bgp_rib_routes(
        self, bgp_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        """Compares the best and multipath IPv4 unicast paths in all VRFs."""
        show_bgp_path = path.join(self.device_path, self.SHOW_BGP_FILENAME_TXT)
        if not path.isfile(show_bgp_path):
            raise ValidationError(f"{self.SHOW_BGP_FILENAME_TXT} was not collected")
        with open(show_bgp_path) as fp:
            show_routes = parse_show_ip_bgp_vrf_all_json(fp.read())
        # Batfish's BGP RIB answer has only the paths it selected.
        selected = [
            r for r in show_routes if r.is_valid and (r.is_bestpath or r.is_multipath)
        ]
        return matched_pairs_to_failures(
            match_pairs(selected, bgp_routes, _diff_bgp_routes_cost)
        )

    def _show_route_processed(
        self, show_routes: Sequence[FrrIpRoute]
    ) -> list[FrrIpRoute]:
        show_routes_updated: list[FrrIpRoute] = []
        for r in show_routes:
            vrf = self._vrf_name(r)

            # Exclude kernel routes
            if r.protocol in ["kernel"]:
                continue

            # FRR shows up active and/or inactive routes in main RIB
            # Skipping inactive routes
            if r.active is False:
                continue

            show_routes_updated.append(
                FrrIpRoute(
                    vrf=vrf,
                    network=r.network,
                    next_hop_int=r.next_hop_int,
                    next_hop_ip=r.next_hop_ip,
                    protocol=r.protocol,
                    admin_distance=r.admin_distance,
                    metric=r.metric,
                    active=r.active,
                    blackhole=r.blackhole,
                )
            )
        return show_routes_updated

    def _vrf_name(self, route: FrrIpRoute) -> str | None:
        """Adding vrf from `show_vrf_cmd` as FRR `show_route` data does not have vrf_name.
        It only has vrf_id. So doing mapping of vrf_id --> vrf_name"""
        if route.vrf is None:
            return "default"
        return self.vrf_mapping.get(str(route.vrf))

    def _show_interfaces(self) -> Sequence[FrrInterface]:
        show_interfaces_path = path.join(
            self.device_path, CumulusFrrValidator.SHOW_INTERFACES_FILENAME_TXT
        )

        assert path.isfile(show_interfaces_path)

        with open(show_interfaces_path) as fp:
            interfaces_text = fp.read()
        return parse_show_interface(interfaces_text)

    @staticmethod
    def _compare_all_interfaces(
        show_interfaces: Sequence[FrrInterface],
        batfish_interfaces: Sequence[InterfaceProperties],
    ) -> dict[Any, Any]:
        diffs: dict[Any, Any] = {
            "batfish_extra": {},
            "batfish_missing": {},
            "batfish_mismatch": {},
        }
        batfish_iface_index = {i.name.lower(): i for i in batfish_interfaces}
        show_iface_index = {i.name.lower(): i for i in show_interfaces}
        for name in batfish_iface_index.keys() - show_iface_index.keys():
            diffs["batfish_extra"][name] = batfish_iface_index[name]
        for name, show_iface_detail in show_iface_index.items():
            if name not in batfish_iface_index:
                # Batfish has only the ports in the device's config.
                if (
                    show_iface_detail.admin
                    or show_iface_detail.bandwidth != UNKNOWN_SPEED_BANDWIDTH
                ):
                    diffs["batfish_missing"][name] = show_iface_detail
                continue
            batfish_mismatch = CumulusFrrValidator._compare_interfaces(
                show_iface_detail, batfish_iface_index[name]
            )
            if batfish_mismatch:
                diffs["batfish_mismatch"][name] = batfish_mismatch
        return diffs

    @staticmethod
    def _compare_interfaces(
        show_iface_detail: FrrInterface, batfish_iface_detail: InterfaceProperties
    ) -> dict[str, str]:
        diff = {}

        show_active = show_iface_detail.admin and bool(show_iface_detail.line)
        if batfish_iface_detail.active != show_active:
            diff["active"] = (
                f"Batfish: {batfish_iface_detail.active}, show_data: {show_active}"
            )

        diff.update(compare_admin_state(show_iface_detail.admin, batfish_iface_detail))

        # FRR shows speed 0 when it has none, e.g., on a loopback.
        if (
            show_iface_detail.bandwidth
            and batfish_iface_detail.bandwidth != show_iface_detail.bandwidth
        ):
            diff["bandwidth"] = (
                f"Batfish: {batfish_iface_detail.bandwidth}, show_data: {show_iface_detail.bandwidth}"
            )

        if batfish_iface_detail.mtu != show_iface_detail.mtu:
            diff["mtu"] = (
                f"Batfish: {batfish_iface_detail.mtu}, show_data: {show_iface_detail.mtu}"
            )

        return diff

    def _parse_routes(self) -> Sequence[FrrIpRoute]:
        show_route_path = self._first_file(
            CumulusFrrValidator.SHOW_ROUTE_FILENAME,
            CumulusFrrValidator.SHOW_ROUTE_FILENAME_TXT,
        )
        assert path.isfile(show_route_path)

        with open(show_route_path) as fp:
            routes_text = fp.read()
        return parse_show_ip_route_vrf_all_json(routes_text)

    @staticmethod
    def _diff_routes_cost(
        show_route: FrrIpRoute, batfish_route: MainRibRoute
    ) -> CostResult:
        if show_route.network != batfish_route.network:
            return [("network", math.inf)]

        cost: CostResult = []
        cost += compute_protocol_cost(show_route.protocol, batfish_route.protocol)

        if show_route.metric != batfish_route.metric:
            cost.append(("metric", 1.0))
        if show_route.admin_distance != batfish_route.admin:
            cost.append(("admin", 1.0))
        if show_route.vrf != batfish_route.vrf:
            cost.append(("vrf", 1.0))
        cost += compute_next_hop_cost(show_route, batfish_route.next_hop)

        return cost


def compute_next_hop_cost(frr_route: FrrIpRoute, next_hop: NextHop) -> CostResult:
    if frr_route.blackhole and isinstance(next_hop, NextHopDiscard):
        return []
    if frr_route.blackhole or isinstance(next_hop, NextHopDiscard):
        return [("next_hop", 10.0)]

    if isinstance(next_hop, NextHopIp):
        if frr_route.next_hop_ip != next_hop.ip:
            return [("next_hop_ip", 1.0)]
        return []
    # For static routes with only next-hop IP, FRR includes the resolved interface,
    # so do not check that it's not present.

    if isinstance(next_hop, NextHopInterface):
        cost: CostResult = []
        if frr_route.next_hop_int != next_hop.interface:
            cost.append(("next_hop_int", 3.0))
        if next_hop.ip and frr_route.next_hop_ip != next_hop.ip:
            cost.append(("next_hop_ip", 1.0))
        return cost

    if isinstance(next_hop, NextHopVtep):
        # A route imported from an EVPN type-5 route: FRR's next hop is the
        # remote VTEP, onlink on the L3 VNI's SVI. The output has no VNI.
        if frr_route.next_hop_ip != next_hop.vtep:
            return [("vtep", 1.0)]
        return []

    raise ValueError("Unsupported next hop " + repr(next_hop))


def compute_protocol_cost(real_protocol: str, batfish_protocol: str) -> CostResult:
    if real_protocol == batfish_protocol:
        return []
    if real_protocol == "bgp" and batfish_protocol in {"bgp", "ibgp"}:
        return []
    if real_protocol == "ospf" and batfish_protocol in {
        "ospf",
        "ospfE1",
        "ospfE2",
        "ospfIA",
        "ospfIS",
    }:
        return []
    return [("protocol", math.inf)]


def _diff_bgp_routes_cost(
    show_route: FrrBgpRoute, batfish_route: BgpRibRoute
) -> CostResult:
    if show_route.network != batfish_route.network:
        return [("network", math.inf)]
    if show_route.vrf != batfish_route.vrf:
        return [("vrf", math.inf)]

    cost: CostResult = []
    protocol = "ibgp" if show_route.path_from == "internal" else "bgp"
    if protocol != batfish_route.protocol:
        cost.append(("protocol", 1.0))
    if show_route.origin.lower() != batfish_route.origin_type.lower():
        cost.append(("origin_type", 1.0))
    if tuple(show_route.as_path) != tuple(batfish_route.as_path):
        cost.append(("as_path", 1.0))
    if (show_route.med or 0) != batfish_route.metric:
        cost.append(("metric", 1.0))
    # FRR prints locPrf only for paths that carry LOCAL_PREF.
    local_pref = 100 if show_route.local_pref is None else show_route.local_pref
    if local_pref != batfish_route.local_preference:
        cost.append(("local_preference", 1.0))
    if show_route.weight != batfish_route.weight:
        cost.append(("weight", 1.0))
    if show_route.communities is not None and show_route.communities != frozenset(
        batfish_route.communities
    ):
        cost.append(("communities", 1.0))
    cost += _bgp_next_hop_cost(show_route, batfish_route.next_hop)
    return cost


def _bgp_next_hop_cost(show_route: FrrBgpRoute, next_hop: NextHop) -> CostResult:
    used = [nh.ip for nh in show_route.next_hops if nh.is_used]
    show_ip = used[0] if used else show_route.next_hops[0].ip
    # FRR shows a path it originated with next hop 0.0.0.0 (or ::); Batfish
    # with discard.
    if show_ip in ("0.0.0.0", "::"):
        return [] if isinstance(next_hop, NextHopDiscard) else [("next_hop", 1.0)]
    if isinstance(next_hop, (NextHopIp, NextHopInterface)) and next_hop.ip == show_ip:
        return []
    if isinstance(next_hop, NextHopVtep) and next_hop.vtep == show_ip:
        return []
    return [("next_hop", 1.0)]
