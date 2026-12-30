import ipaddress
import math
from collections.abc import Sequence
from pathlib import Path
from typing import AbstractSet, Any

import attr
from pybatfish.datamodel import NextHopDiscard, NextHopInterface, NextHopIp

from lab_validation.parsers.fortios.commands.interfaces import (
    parse_get_system_interface,
    parse_get_system_interface_physical,
)
from lab_validation.parsers.fortios.commands.ipsec import (
    parse_get_vpn_ipsec_tunnel_summary,
)
from lab_validation.parsers.fortios.commands.routes import (
    parse_get_router_info_bgp_network,
    parse_get_router_info_routing_table_all,
)
from lab_validation.parsers.fortios.models.interfaces import (
    FortiosInterface,
    FortiosPhysicalInterface,
)
from lab_validation.parsers.fortios.models.routes import FortiosBgpRoute, FortiosRoute
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.batfish_models.runtime_data import NodeRuntimeData

from .utils.ipsec_sessions import DeviceIpsecTunnel, compare_ipsec_sessions
from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# Without VDOMs, every interface is in the root VDOM. Batfish names a VRF
# <vdom>:<vrf number>, and the validator renames device VRFs to match.
_ROOT_VDOM = "root"

# FortiOS omits the local preference of an eBGP route and the metric of a
# route without a MED.
_DEFAULT_LOCAL_PREFERENCE = 100


def _get_speed(speed: int | None, bru: str | None) -> int | None:
    """
    Get speed in bps for specified speed value and bit rate unit.
    If either is None, returns None instead.
    """
    if bru is None or speed is None:
        return None
    bru = bru.lower()
    if bru == "gbps":
        mult = 1e9
    elif bru == "mbps":
        mult = 1e6
    elif bru == "kbps":
        mult = 1e3
    elif bru == "bps":
        mult = 1
    else:
        raise ValueError(f"Unhandled speed bit rate unit: {bru}")
    return speed * int(mult)


def _get_ip_str(addr: str | None, mask: str | None) -> str | None:
    """
    Convert ip address and mask to Batfish-style address with '/' prefix.
    If ip address is 0.0.0.0, returns None instead. Both addr and mask must be specified or both must be None.
    """
    if addr is None or addr == "0.0.0.0":
        return None
    # Addr and mask should either both set or neither is set
    assert mask is not None
    prefixlen = ipaddress.IPv4Network(f"{addr}/{mask}", strict=False).prefixlen
    # Leave host bits alone (ipaddress clobbers these)
    return f"{addr}/{prefixlen}"


def _compare_interfaces(
    iface: FortiosInterface,
    phys_iface: FortiosPhysicalInterface | None,
    bf_iface: InterfaceProperties,
) -> dict[str, str]:
    diff = {}

    if bf_iface.active != (iface.status == "up"):
        diff["active"] = f"Batfish: {bf_iface.active}, Fortios: status={iface.status}"

    ip_str = _get_ip_str(iface.ip_addr, iface.ip_mask)
    if ip_str and ip_str not in bf_iface.all_prefixes:
        diff["ipv4 address"] = f"Batfish: {bf_iface.all_prefixes}, Fortios: {ip_str}"

    if not phys_iface:
        return diff

    fortios_speed = _get_speed(phys_iface.speed, phys_iface.bit_rate_unit)
    if fortios_speed is not None and bf_iface.speed != fortios_speed:
        diff["speed"] = f"Batfish: {bf_iface.speed}, Fortios: {fortios_speed}"

    return diff


class FortiosValidator(VendorValidator):
    def __init__(self, device_path: Path) -> None:
        self.device_path: Path = device_path

    def get_runtime_data(self) -> NodeRuntimeData:
        """Currently produces empty NodeRuntimeData. Pending show interfaces"""
        return NodeRuntimeData()

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        real_routes = [
            attr.evolve(r, vrf=f"{vdom}:{r.vrf}")
            for vdom, text in self._vdom_outputs(
                "get_router_info_routing-table_all.txt", required=True
            )
            for r in parse_get_router_info_routing_table_all(text)
        ]
        # FortiOS does not list local (interface address) routes.
        bf_routes = [r for r in batfish_routes if r.protocol != "local"]
        return matched_pairs_to_failures(
            match_pairs(real_routes, bf_routes, _main_rib_cost)
        )

    def validate_bgp_rib_routes(
        self, batfish_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        """Validating BGP RIB routes from all VRFs"""
        # Snapshots collected before lab_builder have no BGP table. Batfish
        # has only best paths.
        real_routes = [
            attr.evolve(r, vrf=f"{vdom}:{r.vrf}")
            for vdom, text in self._vdom_outputs(
                "get_router_info_bgp_network.txt", required=False
            )
            for r in parse_get_router_info_bgp_network(text)
            if r.best
        ]
        return matched_pairs_to_failures(
            match_pairs(real_routes, batfish_routes, _bgp_rib_cost)
        )

    def validate_ipsec_sessions(
        self, sessions: Sequence[IpsecSession]
    ) -> dict[Any, Any] | None:
        outputs = self._vdom_outputs("get_vpn_ipsec_tunnel_summary.txt", required=False)
        if not outputs:
            return None
        # A tunnel is up when all of its phase-2 selectors are. Batfish merges
        # a tunnel's phase-2 entries into one policy and has one status for
        # them, so it cannot say that a tunnel is partly up.
        device = [
            DeviceIpsecTunnel(
                interface=t.name,
                up=t.selectors_total > 0 and t.selectors_up == t.selectors_total,
                state=f"{t.selectors_up} of {t.selectors_total} selectors up",
            )
            for _, text in outputs
            for t in parse_get_vpn_ipsec_tunnel_summary(text)
        ]
        return compare_ipsec_sessions(device, sessions)

    def _vdom_outputs(self, filename: str, required: bool) -> list[tuple[str, str]]:
        """Returns (VDOM, output) for each VDOM's output of a command.

        A device in multi-VDOM mode has vdom_<name>_<filename> per VDOM.
        Otherwise everything is in the root VDOM, in <filename>.
        """
        vdom_paths = sorted(self.device_path.glob(f"vdom_*_{filename}"))
        if vdom_paths:
            return [
                (p.name[len("vdom_") : -len(f"_{filename}")], p.read_text())
                for p in vdom_paths
            ]
        path = self.device_path / filename
        if not required and not path.is_file():
            return []
        return [(_ROOT_VDOM, path.read_text())]

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        """Validating interfaces"""
        fortios_ifaces, fortios_phys_ifaces = self._get_interfaces()
        diffs: dict[Any, Any] = {}

        batfish_ifaces = {i.name.lower(): i for i in batfish_interfaces}
        real_phys_ifaces = {i.name.lower(): i for i in fortios_phys_ifaces}
        real_ifaces = {i.name.lower(): i for i in fortios_ifaces}

        for name in batfish_ifaces.keys() - real_ifaces.keys():
            diffs[name] = f"Extra interface in Batfish: {batfish_ifaces[name]}"
        for name, iface in real_ifaces.items():
            skip_iface = {
                # interface 'fortilink' is management interface to manage L2 fortiswitch
                "fortilink"
            }
            if name in skip_iface:
                continue
            # vap-switch interfaces are wireless controller SSIDs, e.g. the
            # factory-default 'default-mesh'. Batfish does not model them.
            if iface.type == "vap-switch":
                continue
            if name not in batfish_ifaces:
                diffs[name] = f"Missing interface in Batfish: {iface}"
                continue
            diff = _compare_interfaces(
                iface, real_phys_ifaces.get(name), batfish_ifaces[name]
            )
            if diff:
                diffs[name] = diff
        return diffs

    def _get_interfaces(
        self,
    ) -> tuple[Sequence[FortiosInterface], Sequence[FortiosPhysicalInterface]]:
        """
        Parses and returns a tuple containing a list of interfaces and a list of physical interfaces.
        The physical interface list should be a subset of the first, full interface list.
        """
        ifaces_path = self.device_path / "get_system_interface.txt"
        ifaces_physical_path = self.device_path / "get_system_interface_physical.txt"
        if not ifaces_path.is_file() or not ifaces_physical_path.is_file():
            raise FileNotFoundError(
                "Interfaces file(s) not found (get_system_interface or get_system_interface_physical)"
            )
        return (
            parse_get_system_interface(ifaces_path.read_text()),
            parse_get_system_interface_physical(ifaces_physical_path.read_text()),
        )


def _protocol_cost(fortios: str, batfish: str) -> CostResult:
    if fortios == batfish:
        return []
    # FortiOS does not distinguish iBGP from eBGP routes.
    if fortios == "bgp" and batfish == "ibgp":
        return []
    ospf = {"ospf", "ospfIA", "ospfE1", "ospfE2", "ospfN1", "ospfN2"}
    if fortios in ospf and batfish in ospf:
        return [("ospf subtype", 1.0)]
    return [("protocol", math.inf)]


def _next_hop_cost(route: FortiosRoute, bf: MainRibRoute) -> CostResult:
    nh = bf.next_hop
    if route.discard or isinstance(nh, NextHopDiscard):
        if route.discard and isinstance(nh, NextHopDiscard):
            return []
        return [("asymmetric null route", 10.0)]
    if isinstance(nh, NextHopIp):
        cost: CostResult = []
        if route.next_hop_ip != nh.ip:
            cost.append(("nhip", 1.0))
        return cost
    if isinstance(nh, NextHopInterface):
        cost = []
        if (
            route.next_hop_int is None
            or route.next_hop_int.lower() != nh.interface.lower()
        ):
            cost.append(("nhint", 5.0))
        if route.next_hop_ip != nh.ip:
            cost.append(("nhip", 1.0))
        return cost
    return [("next hop", 10.0)]


def _main_rib_cost(route: FortiosRoute, bf: MainRibRoute) -> CostResult:
    if route.network != bf.network:
        return [("network", math.inf)]
    if route.vrf != bf.vrf:
        return [("vrf", math.inf)]
    cost = _protocol_cost(route.protocol, bf.protocol)
    cost += _next_hop_cost(route, bf)
    if route.admin != bf.admin:
        cost.append(("admin", 1.0))
    if route.metric != bf.metric:
        cost.append(("metric", 1.0))
    return cost


_ORIGINS = {"igp": "i", "egp": "e", "incomplete": "?"}


def _bgp_rib_cost(route: FortiosBgpRoute, bf: BgpRibRoute) -> CostResult:
    if route.network != bf.network:
        return [("network", math.inf)]
    if route.vrf != bf.vrf:
        return [("vrf", math.inf)]
    cost: CostResult = []
    if (route.metric or 0) != bf.metric:
        cost.append(("metric", 1.0))
    local_preference = (
        _DEFAULT_LOCAL_PREFERENCE
        if route.local_preference is None
        else route.local_preference
    )
    if local_preference != bf.local_preference:
        cost.append(("local preference", 1.0))
    if route.weight != bf.weight:
        cost.append(("weight", 1.0))
    if route.as_path != tuple(bf.as_path):
        cost.append(("as path", 1.0))
    if _ORIGINS[bf.origin_type] != route.origin:
        cost.append(("origin type", 1.0))
    nh = bf.next_hop
    if isinstance(nh, NextHopDiscard):
        # A locally originated route.
        if route.next_hop_ip != "0.0.0.0":
            cost.append(("nhip", 1.0))
    elif (
        not isinstance(nh, (NextHopIp, NextHopInterface)) or route.next_hop_ip != nh.ip
    ):
        cost.append(("nhip", 1.0))
    return cost
