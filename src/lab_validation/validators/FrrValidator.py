import math
from collections.abc import Sequence
from os import path
from typing import AbstractSet, Any

import attr
from pybatfish.datamodel.route import NextHopDiscard, NextHopIp, NextHopVtep

from lab_validation.parsers.frr.commands.bgp_routes import (
    BGPD_NOT_RUNNING,
    parse_show_bgp_vrf_all_ipv4_unicast_detail_communities,
    parse_show_ip_bgp_vrf_all_json,
)
from lab_validation.parsers.frr.commands.bgp_summary import (
    parse_show_bgp_vrf_all_summary_json,
)
from lab_validation.parsers.frr.commands.evpn_routes import (
    parse_show_bgp_l2vpn_evpn_route_type_multicast,
    parse_show_bgp_l2vpn_evpn_route_type_prefix,
)
from lab_validation.parsers.frr.commands.evpn_vni import parse_show_evpn_vni_json
from lab_validation.parsers.frr.commands.routes import (
    parse_show_ip_route_vrf_all_json_by_vrf,
)
from lab_validation.parsers.frr.models.evpn_vni import FrrEvpnVni
from lab_validation.parsers.frr.models.routes import FrrEvpnType5Route, FrrIpRoute
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import BgpRibRoute, EvpnRibRoute
from lab_validation.validators.batfish_models.vxlan import (
    EvpnL3Vni,
    VxlanVniProperties,
)

from .CumulusFrrValidator import CumulusFrrValidator, _diff_bgp_routes_cost
from .utils.bgp_sessions import compare_bgp_sessions
from .utils.validation_utils import (
    CostResult,
    match_pairs,
    matched_pairs_to_failures,
)
from .vendor_validator import ValidationError

# Linux interfaces outside the device config: the management port, the docker
# bridge, and pimd's register interfaces. Batfish does not model them.
HOST_ONLY_INTERFACES = frozenset({"eth0", "docker0", "pimreg", "pim6reg"})

# The type and subtype of a route target, as Batfish writes an extended
# community: two-octet AS, IPv4 address, and four-octet AS.
_ROUTE_TARGET_TYPES = frozenset({"2", "258", "514"})


def _diff_evpn_route_cost(
    show_route: FrrEvpnType5Route, batfish_route: EvpnRibRoute
) -> CostResult:
    if show_route.network != batfish_route.network:
        return [("network", math.inf)]
    # The number after the colon in an automatic route distinguisher is an
    # index of the VRF that the device and Batfish each assign.
    show_rd = show_route.route_distinguisher.rsplit(":", 1)[0]
    if show_rd != batfish_route.route_distinguisher.rsplit(":", 1)[0]:
        return [("route_distinguisher", math.inf)]

    cost: CostResult = []
    if batfish_route.vrf != "default":
        cost.append(("vrf", 1.0))
    if batfish_route.protocol != ("ibgp" if show_route.is_internal else "bgp"):
        cost.append(("protocol", 1.0))
    if show_route.origin_type != batfish_route.origin_type.lower():
        cost.append(("origin_type", 1.0))
    if tuple(show_route.as_path) != tuple(batfish_route.as_path):
        cost.append(("as_path", 1.0))
    if show_route.metric != batfish_route.metric:
        cost.append(("metric", 1.0))
    local_pref = show_route.local_preference
    if (100 if local_pref is None else local_pref) != batfish_route.local_preference:
        cost.append(("local_preference", 1.0))
    route_targets = set()
    for community in batfish_route.communities:
        kind, _, value = community.partition(":")
        if kind in _ROUTE_TARGET_TYPES:
            route_targets.add(value)
    if show_route.route_targets != route_targets:
        cost.append(("route_targets", 1.0))
    # FRR shows a path it originated with its own VTEP address and weight
    # 32768; Batfish with next hop discard. Batfish gives a received type-5
    # path a VTEP next hop, and a received type-3 path an IP next hop.
    next_hop = batfish_route.next_hop
    if show_route.weight == 32768:
        next_hop_matches = isinstance(next_hop, NextHopDiscard)
    else:
        next_hop_matches = (
            isinstance(next_hop, NextHopVtep)
            and next_hop.vtep == show_route.next_hop_ip
        ) or (isinstance(next_hop, NextHopIp) and next_hop.ip == show_route.next_hop_ip)
    if not next_hop_matches:
        cost.append(("next_hop", 1.0))
    return cost


class FrrValidator(CumulusFrrValidator):
    """FRR 10 on Linux: containerlab FRR nodes, and the routing stack of SONiC.

    FRR 10 keys 'show ip route vrf all json' by VRF name, unlike the FRR
    shipped with Cumulus. Routes and interfaces on the management port, and
    local routes, are excluded.
    """

    SHOW_BGP_FILENAME_TXT = "vtysh_-c_'show_bgp_vrf_all_ipv4_unicast_json'.txt"
    SHOW_BGP_SUMMARY_FILENAME_TXT = "vtysh_-c_'show_bgp_vrf_all_summary_json'.txt"
    # Collected since the BGP RIB comparison began to compare communities;
    # older labs do not have it, and their communities are not compared.
    SHOW_BGP_DETAIL_FILENAME_TXT = (
        "vtysh_-c_'show_bgp_vrf_all_ipv4_unicast_detail_json'.txt"
    )
    SHOW_EVPN_TYPE5_FILENAME_TXT = (
        "vtysh_-c_'show_bgp_l2vpn_evpn_route_type_prefix'.txt"
    )
    SHOW_EVPN_TYPE3_FILENAME_TXT = (
        "vtysh_-c_'show_bgp_l2vpn_evpn_route_type_multicast'.txt"
    )
    SHOW_EVPN_VNI_FILENAME_TXT = "vtysh_-c_'show_evpn_vni_json'.txt"

    def validate_bgp_rib_routes(
        self, bgp_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        """Compares the best and multipath IPv4 unicast paths in all VRFs.

        A path's communities are compared too when the lab collected
        'show bgp vrf all ipv4 unicast detail json', the only form that
        prints them.
        """
        show_bgp_path = path.join(self.device_path, self.SHOW_BGP_FILENAME_TXT)
        if not path.isfile(show_bgp_path):
            raise ValidationError(f"{self.SHOW_BGP_FILENAME_TXT} was not collected")
        with open(show_bgp_path) as fp:
            show_routes = parse_show_ip_bgp_vrf_all_json(fp.read())
        detail_path = path.join(self.device_path, self.SHOW_BGP_DETAIL_FILENAME_TXT)
        if path.isfile(detail_path):
            with open(detail_path) as fp:
                communities = parse_show_bgp_vrf_all_ipv4_unicast_detail_communities(
                    fp.read()
                )
            show_routes = [
                attr.evolve(
                    r, communities=communities.get((r.vrf, r.network, r.peer_id))
                )
                for r in show_routes
            ]
        # Batfish's BGP RIB answer has only the paths it selected.
        selected = [
            r for r in show_routes if r.is_valid and (r.is_bestpath or r.is_multipath)
        ]
        return matched_pairs_to_failures(
            match_pairs(selected, bgp_routes, _diff_bgp_routes_cost)
        )

    def validate_evpn_rib_routes(
        self, evpn_routes: Sequence[EvpnRibRoute]
    ) -> dict[Any, Any] | None:
        """Compares the best and multipath EVPN type-5 and type-3 paths.

        Each type is compared when the node's snapshot has its command's output
        ('show bgp l2vpn evpn route type prefix' or '... type multicast').
        With only one of them, Batfish's routes of the other type are
        compared too, and so reported as Batfish only. Of the communities,
        only route targets are compared: the commands print the extended
        communities alone. Returns None when the snapshot has neither.
        """
        show_routes: list[FrrEvpnType5Route] = []
        collected = False
        for filename, parse in (
            (
                self.SHOW_EVPN_TYPE5_FILENAME_TXT,
                parse_show_bgp_l2vpn_evpn_route_type_prefix,
            ),
            (
                self.SHOW_EVPN_TYPE3_FILENAME_TXT,
                parse_show_bgp_l2vpn_evpn_route_type_multicast,
            ),
        ):
            show_path = path.join(self.device_path, filename)
            if path.isfile(show_path):
                collected = True
                with open(show_path) as fp:
                    show_routes.extend(parse(fp.read()))
        if not collected:
            return None
        selected = [
            r for r in show_routes if r.is_valid and (r.is_bestpath or r.is_multipath)
        ]
        return matched_pairs_to_failures(
            match_pairs(selected, evpn_routes, _diff_evpn_route_cost)
        )

    def validate_bgp_sessions(
        self, sessions: Sequence[BgpSessionState]
    ) -> dict[Any, Any] | None:
        summary = path.join(self.device_path, self.SHOW_BGP_SUMMARY_FILENAME_TXT)
        if not path.isfile(summary):
            return None
        with open(summary) as fp:
            text = fp.read()
        if text.strip() == BGPD_NOT_RUNNING:
            return None
        device = [
            BgpSessionState(
                vrf=p.vrf, remote_ip=p.peer, established=p.state == "Established"
            )
            for p in parse_show_bgp_vrf_all_summary_json(text)
        ]
        return compare_bgp_sessions(device, sessions)

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        show_interfaces = [
            i for i in self._show_interfaces() if i.name not in HOST_ONLY_INTERFACES
        ]
        diffs = self._compare_all_interfaces(show_interfaces, batfish_interfaces)
        return {kind: found for kind, found in diffs.items() if found}

    def validate_vxlan_vni_properties(
        self, vnis: Sequence[VxlanVniProperties]
    ) -> dict[Any, Any] | None:
        """Compares the L2 VNIs and their flood lists with 'show evpn vni json'.

        Failures are keyed by VNI. Returns None when the lab did not collect the
        command or the device lists no L2 VNI.
        """
        device = {v.vni: v for v in self._evpn_vnis() if v.vni_type == "L2"}
        if not device:
            return None
        batfish = {v.vni: v for v in vnis if v.vlan is not None}
        failures: dict[Any, Any] = {}
        for vni, dev in sorted(device.items()):
            bf_vni = batfish.get(vni)
            if bf_vni is None:
                failures[vni] = "VNI missing in Batfish"
            elif bf_vni.vtep_flood_list != dev.remote_vteps:
                failures[vni] = {
                    "vtep_flood_list": {
                        "device": sorted(dev.remote_vteps),
                        "batfish": f"multicast group {bf_vni.multicast_group}"
                        if bf_vni.vtep_flood_list is None
                        else sorted(bf_vni.vtep_flood_list),
                    }
                }
        for vni in sorted(set(batfish) - set(device)):
            failures[vni] = {"device": "not an L2 VNI", "batfish": "L2 VNI"}
        return failures

    def validate_vxlan_l3_vnis(
        self, vnis: Sequence[EvpnL3Vni]
    ) -> dict[Any, Any] | None:
        """Checks that Batfish has each L3 VNI of 'show evpn vni json', in the
        VRF the device associates it with.

        An L3 VNI with no VXLAN device is not compared: the output has no state,
        and this is the only sign that a VNI is not in use. Returns None when
        the lab did not collect the command or no L3 VNI is left.
        """
        device = [
            v
            for v in self._evpn_vnis()
            if v.vni_type == "L3" and v.vxlan_interface is not None
        ]
        if not device:
            return None
        batfish = {(v.vni, v.vrf) for v in vnis}
        failures: dict[Any, Any] = {}
        for dev in sorted(device, key=lambda v: v.vni):
            if (dev.vni, dev.tenant_vrf) in batfish:
                continue
            vrfs = sorted(vrf for vni, vrf in batfish if vni == dev.vni)
            failures[dev.vni] = (
                {"vrf": {"device": dev.tenant_vrf, "batfish": ", ".join(vrfs)}}
                if vrfs
                else "VNI missing in Batfish"
            )
        return failures

    def _evpn_vnis(self) -> list[FrrEvpnVni]:
        show_path = path.join(self.device_path, self.SHOW_EVPN_VNI_FILENAME_TXT)
        if not path.isfile(show_path):
            return []
        with open(show_path) as fp:
            return parse_show_evpn_vni_json(fp.read())

    def _parse_routes(self) -> Sequence[FrrIpRoute]:
        with open(
            path.join(self.device_path, CumulusFrrValidator.SHOW_ROUTE_FILENAME_TXT)
        ) as fp:
            return parse_show_ip_route_vrf_all_json_by_vrf(fp.read())

    def _vrf_name(self, route: FrrIpRoute) -> str | None:
        return route.vrf

    def _show_route_processed(
        self, show_routes: Sequence[FrrIpRoute]
    ) -> list[FrrIpRoute]:
        # FRR 10 also lists a "local" /32 for each interface address; Batfish's
        # FRR model does not generate local routes. See
        # https://github.com/batfish/lab-validation/issues/248
        return [
            r
            for r in super()._show_route_processed(show_routes)
            if r.next_hop_int not in HOST_ONLY_INTERFACES and r.protocol != "local"
        ]
