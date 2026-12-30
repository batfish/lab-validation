import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import AbstractSet, Any

from pybatfish.datamodel.route import (
    NextHop,
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVtep,
)

from lab_validation.parsers.nxos.commands.bgp_route import parse_show_ip_bgp_all
from lab_validation.parsers.nxos.commands.eigrp import (
    parse_show_ip_eigrp_neighbors_detail,
)
from lab_validation.parsers.nxos.commands.evpn_routes import parse_show_bgp_l2vpn_evpn
from lab_validation.parsers.nxos.commands.interfaces import parse_show_interface
from lab_validation.parsers.nxos.commands.nve import (
    parse_show_nve_vni,
    parse_show_nve_vni_ingress_replication,
)
from lab_validation.parsers.nxos.commands.routes import parse_show_ip_route_vrf_all
from lab_validation.parsers.nxos.commands.spanning_tree import (
    parse_show_spanning_tree,
)
from lab_validation.parsers.nxos.models.interfaces import NxosInterface
from lab_validation.parsers.nxos.models.nve import NxosNveVni
from lab_validation.parsers.nxos.models.routes import (
    NxosBgpRoute,
    NxosEvpnRoute,
    NxosMainRibRoute,
)
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.runtime_data import (
    InterfaceRuntimeData,
    NodeRuntimeData,
)
from lab_validation.validators.batfish_models.vxlan import (
    EvpnL3Vni,
    VxlanVniProperties,
)

from .utils.igp_adjacencies import (
    MANAGEMENT_VRFS,
    DeviceIgpNeighbor,
    compare_igp_adjacencies,
)
from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# NX-OS's response to a command it rejects.
_INVALID_COMMAND = re.compile(r"\s*\^\s*\n% Invalid command at '\^' marker\.\s*")


# Bandwidth (bits/s) that N9Kv under vrnetlab reports for mgmt0.
_VRNETLAB_MGMT_BANDWIDTH = 65_535_000_000


class NxosValidator(VendorValidator):
    def __init__(self, device_path: Path) -> None:
        self.device_path: Path = device_path
        # Parsing interfaces show data is dang slow; cache them.
        self.interfaces: Sequence[NxosInterface] | None = None

    def get_runtime_data(self) -> NodeRuntimeData:
        interfaces = self._get_interfaces()
        return NodeRuntimeData(
            interfaces={
                iface.name: InterfaceRuntimeData(
                    bandwidth=iface.bandwidth, lineUp=iface.line, speed=None
                )
                for iface in interfaces
                if iface.is_physical()
            }
        )

    def validate_igp_adjacencies(
        self, adjacencies: Sequence[IgpAdjacency]
    ) -> dict[Any, Any] | None:
        """Compares the listed EIGRP neighbors with Batfish's eigrpEdges."""
        # "vrf all" is "vrf_ALL" in the file names of older labs.
        paths = [
            path
            for suffix in ("all", "ALL")
            if (
                path := self.device_path
                / f"show_ip_eigrp_neighbors_detail_vrf_{suffix}.txt"
            ).exists()
        ]
        if not paths:
            return None
        text = paths[0].read_text()
        # NX-OS rejects the command when "feature eigrp" is not enabled.
        neighbors = (
            []
            if _INVALID_COMMAND.fullmatch(text)
            else parse_show_ip_eigrp_neighbors_detail(text)
        )
        device = [
            DeviceIgpNeighbor(
                protocol="EIGRP",
                interface=n.interface,
                address=n.address,
                state="listed",
                adjacent=True,
            )
            for n in neighbors
            if n.vrf not in MANAGEMENT_VRFS
        ]
        return compare_igp_adjacencies(
            device, [a for a in adjacencies if a.protocol == "EIGRP"]
        )

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        nxos_interfaces = self._get_interfaces()

        diffs: dict[Any, Any] = {}
        batfish_index = {i.name.lower(): i for i in batfish_interfaces}
        real_index = {i.name.lower(): i for i in nxos_interfaces}
        for name in batfish_index.keys() - real_index.keys():
            diffs[name] = f"Extra interface in Batfish: {batfish_index[name]}"
        for name, nxos_if in real_index.items():
            if name not in batfish_index:
                diffs[name] = f"Missing interface in Batfish: {nxos_if}"
                continue
            diff = NxosValidator._compare_interfaces(
                nxos_if, batfish_index[name], vni_ifaces
            )
            if diff:
                diffs[name] = diff

        # Edge ports of spanning tree, which Batfish reports as
        # Spanning_Tree_Portfast.
        for name, diff in NxosValidator._compare_stp_edge(
            self._get_stp_edge(), batfish_index
        ).items():
            existing = diffs.get(name)
            if isinstance(existing, dict):
                existing.update(diff)
            elif existing is None:
                diffs[name] = diff
        return diffs

    @staticmethod
    def _compare_stp_edge(
        real_edge: Mapping[str, bool],
        batfish_index: Mapping[str, InterfaceProperties],
    ) -> dict[str, dict[str, str]]:
        diffs: dict[str, dict[str, str]] = {}
        for name, is_edge in real_edge.items():
            bf_if = batfish_index.get(name.lower())
            if bf_if is None:
                # Reported as a missing interface, if it is one.
                continue
            if bool(bf_if.spanning_tree_portfast) != is_edge:
                diffs[name.lower()] = {
                    "spanning_tree_portfast": (
                        f"Batfish: {bf_if.spanning_tree_portfast}, NXOS: edge={is_edge}"
                    )
                }
        return diffs

    def _get_stp_edge(self) -> Mapping[str, bool]:
        stp_path = self.device_path / "show_spanning-tree.txt"
        if not stp_path.is_file():
            return {}
        return parse_show_spanning_tree(stp_path.read_text())

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        nxos_routes = self._get_main_rib_all_vrfs()

        return NxosValidator._validate_main_rib_routes(batfish_routes, nxos_routes)

    @staticmethod
    def _validate_main_rib_routes(
        batfish_routes: Sequence[MainRibRoute], nxos_routes: Sequence[NxosMainRibRoute]
    ) -> dict[Any, Any]:
        # Drop mgmt routes and hsrp routes (https://github.com/batfish/lab-validation/issues/59)
        # Drop the management VRF: vrnetlab injects routes (e.g. a default route) and brings mgmt0
        # up out of band, neither of which is in the startup config Batfish parses.
        validate_routes = [
            r
            for r in nxos_routes
            if r.protocol != "hsrp"
            and r.vrf != "management"
            and (r.next_hop_int is None or not r.next_hop_int.startswith("mgmt"))
        ]
        batfish_routes = [r for r in batfish_routes if r.vrf != "management"]

        matched_routes = match_pairs(
            batfish_routes,
            validate_routes,
            NxosValidator._diff_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes, batfish_is_left=True)

    @staticmethod
    def _diff_routes_cost(
        batfish_route: MainRibRoute, nxos_route: NxosMainRibRoute
    ) -> CostResult:
        if nxos_route.network != batfish_route.network:
            return [("network", math.inf)]
        if nxos_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]

        cost = []
        cost += NxosValidator.compute_protocol_cost(
            nxos_route.protocol, batfish_route.protocol
        )
        cost += NxosValidator.compute_next_hop_cost(nxos_route, batfish_route.next_hop)

        if nxos_route.metric != batfish_route.metric:
            cost.append(("metric", 1.0))
        if nxos_route.admin != batfish_route.admin:
            cost.append(("admin", 2.0))
        if not NxosValidator._tag_compatible(batfish_route.tag, nxos_route.tag):
            cost.append(("tag", 1.0))
        return cost

    def validate_bgp_rib_routes(self, routes: Sequence[BgpRibRoute]) -> dict[Any, Any]:
        """Validating BGP RIB routes from all VRFs"""
        return NxosValidator._validate_bgp_rib_routes(
            self._get_bgp_rib_all_vrfs(), routes
        )

    def validate_evpn_rib_routes(
        self, batfish_routes: Sequence[EvpnRibRoute]
    ) -> dict[Any, Any]:
        nxos_routes = self._get_evpn_routes()
        if nxos_routes is None:
            return {}
        return NxosValidator._validate_evpn_rib_routes(nxos_routes, batfish_routes)

    @staticmethod
    def _validate_bgp_rib_routes(
        nxos_routes: Sequence[NxosBgpRoute], batfish_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        # For now, drop non-best-path routes.
        validate_routes = [r for r in nxos_routes if r.best_path]

        matched_routes = match_pairs(
            batfish_routes,
            validate_routes,
            NxosValidator._diff_bgp_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes, batfish_is_left=True)

    @staticmethod
    def _diff_bgp_routes_cost(
        batfish_route: BgpRibRoute, nxos_route: NxosBgpRoute
    ) -> CostResult:
        if nxos_route.network != batfish_route.network:
            return [("network", math.inf)]
        if nxos_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]

        cost = []
        cost += NxosValidator.compute_bgp_protocol_cost(
            nxos_route.protocol, batfish_route.protocol
        )
        cost.extend(
            NxosValidator._diff_bgp_next_hop_cost(batfish_route.next_hop, nxos_route)
        )

        # NX-OS does not show AD in BGP routes

        if nxos_route.metric != batfish_route.metric:
            cost.append(("metric", 1.0))

        # NX-OS does not show tag in BGP routes

        if nxos_route.local_preference != batfish_route.local_preference:
            cost.append(("local_preference", 1.0))
        if nxos_route.weight != batfish_route.weight:
            cost.append(("weight", 1.0))
        if nxos_route.as_path != batfish_route.as_path:
            cost.append(("as_path", 1.0))
        if not NxosValidator._bgp_origin_type_compatible(
            batfish_route.origin_type, nxos_route.origin_type
        ):
            cost.append(("origin_type", 1.0))

        return cost

    @staticmethod
    def _diff_bgp_next_hop_cost(
        next_hop: NextHop, nxos_route: NxosBgpRoute
    ) -> CostResult:
        cost = []
        if isinstance(next_hop, NextHopDiscard):
            if nxos_route.next_hop_ip != "0.0.0.0":
                # asymmetric next hop
                cost.append(("nhip", 2.0))
        elif isinstance(next_hop, NextHopIp):
            if nxos_route.next_hop_ip == "0.0.0.0":
                # asymmetric next hop
                cost.append(("nhip", 2.0))
            elif nxos_route.next_hop_ip != next_hop.ip:
                cost.append(("nhip", 1.0))
        elif isinstance(next_hop, NextHopInterface):
            if nxos_route.next_hop_ip != "0.0.0.0":
                # TODO: confirm it should be 0.0.0.0 for unnumbered
                # asymmetric
                cost.append(("nhip", 2.0))
            else:
                # TODO: validate interface for unnumbered NXOS next hop if possible
                pass
        elif isinstance(next_hop, NextHopVtep):
            # TODO: cannot validate VNI until NX-OS source of truth is changed to detail
            if nxos_route.next_hop_ip == "0.0.0.0":
                # asymmetric next hop
                cost.append(("nhip", 2.0))
            elif nxos_route.next_hop_ip != next_hop.vtep:
                cost.append(("nhip", 1.0))
        else:
            raise ValueError("Unsupported next hop " + repr(next_hop))
        return cost

    def validate_vxlan_vni_properties(
        self, vnis: Sequence[VxlanVniProperties]
    ) -> dict[Any, Any] | None:
        """Compares Batfish's L2 VNIs with `show nve vni` and each L2 VNI's
        flood list with `show nve vni ingress-replication`.

        None (the test skips) when neither output was collected or holds a
        table, as on a device without `feature nv overlay`.
        """
        flood_lists = self._get_nve_vni_flood_lists()
        nve_vnis = self._get_nve_vnis()
        if flood_lists is None and nve_vnis is None:
            return None
        failures: dict[Any, Any] = {}
        if flood_lists is not None:
            failures.update(
                NxosValidator._validate_vxlan_vni_properties(flood_lists, vnis)
            )
        if nve_vnis is not None:
            for vni, failure in NxosValidator._validate_l2_vnis(nve_vnis, vnis).items():
                failures[vni] = [failures[vni], failure] if vni in failures else failure
        return failures

    def validate_vxlan_l3_vnis(
        self, vnis: Sequence[EvpnL3Vni]
    ) -> dict[Any, Any] | None:
        """Checks that Batfish has each L3 VNI `show nve vni` lists as Up, in
        the VRF the device associates it with.

        None (the test skips) when `show nve vni` was not collected, holds no
        table, or lists no L3 VNI that is Up.
        """
        nve_vnis = self._get_nve_vnis()
        if nve_vnis is None:
            return None
        if not any(v.vni_type == "L3" and v.state == "Up" for v in nve_vnis):
            return None
        return NxosValidator._validate_l3_vnis(nve_vnis, vnis)

    def _get_nve_vni_flood_lists(self) -> dict[int, frozenset[str]] | None:
        path = self.device_path / "show_nve_vni_ingress-replication.txt"
        if not path.is_file():
            return None
        device_vnis = parse_show_nve_vni_ingress_replication(path.read_text())
        if device_vnis is None:
            return None
        return {v.vni: frozenset(v.replication_list) for v in device_vnis}

    def _get_nve_vnis(self) -> list[NxosNveVni] | None:
        path = self.device_path / "show_nve_vni.txt"
        if not path.is_file():
            return None
        return parse_show_nve_vni(path.read_text())

    @staticmethod
    def _validate_l2_vnis(
        nve_vnis: Sequence[NxosNveVni], vnis: Sequence[VxlanVniProperties]
    ) -> dict[Any, Any]:
        """Failures keyed by VNI.

        Each L2 VNI the device lists as Up should be in Batfish with the same
        VLAN and, when the device floods it to a multicast group, the same
        group. Batfish should have no L2 VNI that the device does not list as
        Up.
        """
        device = {v.vni: v for v in nve_vnis if v.vni_type == "L2" and v.state == "Up"}
        batfish = {v.vni: v for v in vnis if v.vlan is not None}
        failures: dict[Any, Any] = {}
        for vni, dev in sorted(device.items()):
            bf_vni = batfish.get(vni)
            if bf_vni is None:
                failures[vni] = "VNI missing in Batfish"
                continue
            diff: dict[str, Any] = {}
            if str(bf_vni.vlan) != dev.bd_or_vrf:
                diff["vlan"] = {"device": dev.bd_or_vrf, "batfish": bf_vni.vlan}
            device_group = (
                dev.multicast_group
                if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", dev.multicast_group)
                else None
            )
            if device_group != bf_vni.multicast_group:
                diff["multicast_group"] = {
                    "device": dev.multicast_group,
                    "batfish": bf_vni.multicast_group,
                }
            if diff:
                failures[vni] = diff
        states = {v.vni: f"{v.vni_type} {v.state}" for v in nve_vnis}
        for vni in sorted(set(batfish) - set(device)):
            failures[vni] = {
                "device": states.get(vni, "not listed"),
                "batfish": "L2 VNI",
            }
        return failures

    @staticmethod
    def _validate_l3_vnis(
        nve_vnis: Sequence[NxosNveVni], vnis: Sequence[EvpnL3Vni]
    ) -> dict[Any, Any]:
        """Failures keyed by VNI, one for each L3 VNI the device lists as Up
        that Batfish does not have in the device's VRF for it."""
        failures: dict[Any, Any] = {}
        for dev in sorted(nve_vnis, key=lambda v: v.vni):
            if dev.vni_type != "L3" or dev.state != "Up":
                continue
            bf_vrfs = sorted(v.vrf for v in vnis if v.vni == dev.vni)
            if dev.bd_or_vrf not in bf_vrfs:
                failures[dev.vni] = {
                    "device": f"L3 VNI of VRF {dev.bd_or_vrf}",
                    "batfish": (
                        f"in VRF {bf_vrfs}" if bf_vrfs else "VNI missing in Batfish"
                    ),
                }
        return failures

    @staticmethod
    def _validate_vxlan_vni_properties(
        device_flood_lists: dict[int, frozenset[str]],
        vnis: Sequence[VxlanVniProperties],
    ) -> dict[Any, Any]:
        """Failures keyed by VNI.

        The device lists every VNI that uses ingress replication, with the
        VTEPs it replicates to (possibly none). A VNI it does not list does
        not use ingress replication, so Batfish should flood it to no VTEP.
        """
        batfish = {v.vni: v for v in vnis}
        failures: dict[Any, Any] = {}
        for vni, device_list in sorted(device_flood_lists.items()):
            bf_vni = batfish.get(vni)
            if bf_vni is None:
                failures[vni] = "VNI missing in Batfish"
                continue
            if bf_vni.vtep_flood_list is None:
                failures[vni] = {
                    "device": sorted(device_list),
                    "batfish": f"multicast group {bf_vni.multicast_group}",
                }
            elif bf_vni.vtep_flood_list != device_list:
                failures[vni] = {
                    "device": sorted(device_list),
                    "batfish": sorted(bf_vni.vtep_flood_list),
                }
        for vni, bf_vni in sorted(batfish.items()):
            if vni not in device_flood_lists and bf_vni.vtep_flood_list:
                failures[vni] = {
                    "device": "no ingress replication",
                    "batfish": sorted(bf_vni.vtep_flood_list),
                }
        return failures

    @staticmethod
    def _validate_evpn_rib_routes(
        nxos_routes: Sequence[NxosEvpnRoute],
        batfish_routes: Sequence[EvpnRibRoute],
    ) -> dict[Any, Any]:
        validate_routes = [r for r in nxos_routes if r.best_path]
        matched_routes = match_pairs(
            validate_routes,
            batfish_routes,
            NxosValidator._diff_evpn_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    @staticmethod
    def _diff_evpn_routes_cost(
        nxos_route: NxosEvpnRoute,
        batfish_route: EvpnRibRoute,
    ) -> CostResult:
        if nxos_route.network != batfish_route.network:
            return [("network", math.inf)]
        if nxos_route.route_distinguisher != batfish_route.route_distinguisher:
            return [("route_distinguisher", math.inf)]

        cost: CostResult = []

        next_hop = batfish_route.next_hop
        bf_nhip = (
            next_hop.ip
            if isinstance(next_hop, (NextHopIp, NextHopInterface))
            else next_hop.vtep
            if isinstance(next_hop, NextHopVtep)
            else None
        )
        if bf_nhip is not None and bf_nhip != nxos_route.next_hop_ip:
            cost.append(("next_hop_ip", 10.0))

        nxos_metric = 0 if nxos_route.metric is None else nxos_route.metric
        if batfish_route.metric != nxos_metric:
            cost.append(("metric", 1.0))
        if batfish_route.local_preference != nxos_route.local_preference:
            cost.append(("local_preference", 1.0))
        if batfish_route.as_path != nxos_route.as_path:
            cost.append(("as_path", 1.0))
        if not NxosValidator._bgp_origin_type_compatible(
            batfish_route.origin_type, nxos_route.origin_type
        ):
            cost.append(("origin_type", 1.0))

        return cost

    @staticmethod
    def _compare_interfaces(
        nxos_interface: NxosInterface,
        batfish_if: InterfaceProperties,
        vni_ifaces: AbstractSet[str] = frozenset(),
    ) -> dict[str, str]:
        diff = {}

        is_mgmt = batfish_if.name.startswith("mgmt")
        # VLAN interfaces backed by VXLAN VNIs are inactive pre-dataplane in
        # Batfish but come up once VXLAN tunnels establish on the real device.
        is_vni_predataplane = (
            not batfish_if.active
            and nxos_interface.admin
            and nxos_interface.line
            and batfish_if.name in vni_ifaces
        )
        if batfish_if.active != (nxos_interface.admin and nxos_interface.line):
            if not is_mgmt and not is_vni_predataplane:
                diff["active"] = (
                    f"Batfish: {batfish_if.active}, NXOS: admin={nxos_interface.admin} line={nxos_interface.line}"
                )

        nxos_bw = nxos_interface.bandwidth
        if batfish_if.bandwidth != nxos_bw:
            if not batfish_if.active and batfish_if.name.startswith("port-channel"):
                # https://github.com/batfish/lab-validation/issues/60
                # NX-OS sticks a default bandwidth on down port-channel, but Batfish does not.
                # No obvious reason to care about this.
                pass
            elif is_mgmt and nxos_bw == _VRNETLAB_MGMT_BANDWIDTH:
                # vrnetlab N9Kv reports the virtual maximum bandwidth on mgmt0.
                pass
            else:
                diff["bandwidth"] = f"Batfish: {batfish_if.bandwidth}, NXOS: {nxos_bw}"

        if batfish_if.mtu != nxos_interface.mtu:
            diff["mtu"] = f"Batfish: {batfish_if.mtu}, NXOS: {nxos_interface.mtu}"

        if str(batfish_if.switchport_mode).lower() != str(nxos_interface.mode).lower():
            diff["switchport_mode"] = (
                f"Batfish: {batfish_if.switchport_mode}, NXOS: {nxos_interface.mode}"
            )

        return diff

    @staticmethod
    def _tag_compatible(bf_tag: int | None, tag: int | None) -> bool:
        if bf_tag == tag:
            return True
        if (bf_tag is None or bf_tag == 0) and (tag is None or tag == 0):
            return True
        return False

    @staticmethod
    def _bgp_origin_type_compatible(bf: str, nx: str) -> bool:
        if bf == "igp":
            return bool(nx == "i")
        elif bf == "egp":
            return bool(nx == "e")
        assert bf == "incomplete"
        return bool(nx == "?")

    def _get_main_rib_all_vrfs(self) -> Sequence[NxosMainRibRoute]:
        """Parses and returns the main rib for all VRFs."""

        default_vrf_routes_path = self.device_path / "show_ip_route_vrf_all.txt"
        assert default_vrf_routes_path.is_file()

        return parse_show_ip_route_vrf_all(default_vrf_routes_path.read_text())

    def _get_interfaces(self) -> Sequence[NxosInterface]:
        """Parses and returns the interfaces."""
        if self.interfaces is not None:
            return self.interfaces

        interfaces: Sequence[NxosInterface] = []
        default_interfaces_path = self.device_path / "show_interface.txt"
        if default_interfaces_path.is_file():
            interfaces = parse_show_interface(default_interfaces_path.read_text())
        self.interfaces = interfaces
        return interfaces

    def _get_bgp_rib_all_vrfs(self) -> Sequence[NxosBgpRoute]:
        """Parses and returns the BGP rib for all VRFs."""

        default_bgp_routes_path = self.device_path / "show_ip_bgp_vrf_all.txt"
        if not default_bgp_routes_path.is_file():
            return []

        file_text = default_bgp_routes_path.read_text()
        if not file_text.strip():
            return []
        if _INVALID_COMMAND.fullmatch(file_text) and not self._running_config_has(
            "feature bgp"
        ):
            # NX-OS rejects `show ip bgp` when `feature bgp` is not enabled.
            return []

        return parse_show_ip_bgp_all(file_text)

    def _running_config_has(self, command: str) -> bool:
        """Whether the collected running config has the line `command`."""
        config = (
            self.device_path.parent.parent
            / "configs"
            / self.device_path.name
            / "show_running-config.txt"
        )
        if not config.is_file():
            # A lab with configs_from_startup keeps the running
            # config with the show outputs.
            config = self.device_path / "show_running-config.txt"
        return command in (line.strip() for line in config.read_text().splitlines())

    def _get_evpn_routes(self) -> Sequence[NxosEvpnRoute] | None:
        """Parses and returns EVPN routes from show bgp l2vpn evpn.

        None if the command's output was not collected.
        """

        evpn_path = self.device_path / "show_bgp_l2vpn_evpn.txt"
        if not evpn_path.is_file():
            return None

        file_text = evpn_path.read_text()
        if not file_text.strip():
            return []
        if _INVALID_COMMAND.fullmatch(file_text) and not self._running_config_has(
            "nv overlay evpn"
        ):
            # NX-OS rejects `show bgp l2vpn evpn` without `nv overlay evpn`.
            return []

        return parse_show_bgp_l2vpn_evpn(file_text)

    @staticmethod
    def compute_protocol_cost(nxos_protocol: str, batfish_protocol: str) -> CostResult:
        """Computes the cost related to protocol differences in Main RIB."""
        batfish_protocol = batfish_protocol
        if nxos_protocol == batfish_protocol:
            return []

        if nxos_protocol == "direct" and batfish_protocol == "connected":
            return []

        if nxos_protocol == "bgp" and batfish_protocol == "aggregate":
            # In Main RIB, NX-OS just says BGP, not aggregate.
            return []

        if nxos_protocol in {"bgp", "ibgp"} and batfish_protocol in {"ibgp", "bgp"}:
            # Not equal, so one is ebgp and one is ibgp
            return [("bgp subtype", 1.0)]

        ospf_sub_types = {"ospf", "ospfE1", "ospfE2", "ospfIA"}
        if nxos_protocol in ospf_sub_types and batfish_protocol in ospf_sub_types:
            return [("ospf subtype", 1.0)]

        isis_sub_types = {"isisL1", "isisL2", "isisEL1", "isisEL2"}
        if nxos_protocol in isis_sub_types and batfish_protocol in isis_sub_types:
            return [("isis subtype", 1.0)]

        # Protocols are incompatible.
        return [("protocol", math.inf)]

    @staticmethod
    def compute_bgp_protocol_cost(
        nxos_protocol: str, batfish_protocol: str
    ) -> CostResult:
        """Computes the cost related to protocol differences in BGP RIB."""
        batfish_protocol = batfish_protocol
        if nxos_protocol == batfish_protocol:
            return []

        if nxos_protocol == "bgp_aggregate" and batfish_protocol == "aggregate":
            # In BGP RIB, NX-OS indicates aggregate.
            return []

        return [("bgp subtype", 1.0)]

    @staticmethod
    def compute_next_hop_cost(
        nxos_route: NxosMainRibRoute, next_hop: NextHop
    ) -> CostResult:
        """Computes the cost related to next hops."""
        # A route is learned via EVPN when NX-OS marks it "(evpn)", or when
        # it is a BGP route with a segment ID: NX-OS 10.3 prints "segid:
        # <vni> tunnelid: <vtep> encap: VXLAN" for an EVPN Type 5 route
        # without the "(evpn)" marker. A static route that resolves over a
        # tunnel also has a segment ID, but its next hop is still an IP.
        over_vxlan = nxos_route.evpn or (
            nxos_route.segid is not None
            and nxos_route.protocol in ("bgp", "ibgp", "ebgp")
        )
        if isinstance(next_hop, NextHopVtep):
            if not over_vxlan:
                return [("asymmetric vtep", 10.0)]
            ret = []
            if nxos_route.segid != next_hop.vni:
                ret.append(("vni", 1.0))
            if nxos_route.tunnelid != next_hop.vtep:
                ret.append(("vtep", 1.0))
            return ret
        elif over_vxlan:
            return [("asymmetric vtep", 10.0)]

        if isinstance(next_hop, NextHopDiscard):
            if nxos_route.next_hop_int == "Null0":
                return []
            return [("asymmetric null route", 10.0)]
        elif nxos_route.next_hop_int == "Null0":
            return [("asymmetric null route", 10.0)]

        if isinstance(next_hop, NextHopIp):
            if nxos_route.next_hop_ip != next_hop.ip:
                return [("nhip", 1.0)]
            if nxos_route.protocol == "static" and nxos_route.next_hop_int is not None:
                # NX-OS does not put resolved interface, so if it has one then Batfish messed up.
                return [("asymmetric nhint", 5.0)]
            return []

        if isinstance(next_hop, NextHopInterface):
            ret = []
            if nxos_route.next_hop_int is None:
                ret.append(("asymmetric nhint", 5.0))
            elif next_hop.interface.lower() != nxos_route.next_hop_int.lower():
                ret.append(("nhint", 5.0))
            if next_hop.ip is not None and next_hop.ip != nxos_route.next_hop_ip:
                ret.append(("nhip", 1.0))
            return ret

        raise ValueError("Unsupported next hop " + repr(next_hop))
