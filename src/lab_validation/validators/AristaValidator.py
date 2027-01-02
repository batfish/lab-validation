import functools
import ipaddress
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import AbstractSet, Any

import attr
from pybatfish.datamodel import (
    NextHop,
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVrf,
    NextHopVtep,
)

from lab_validation.parsers.arista.commands.bgp_neighbors import (
    parse_show_ip_bgp_neighbors_vrf_all_json,
)
from lab_validation.parsers.arista.commands.bgp_routes import (
    parse_show_bgp_ipv4_unicast_detail_vrf_all_json_communities,
    parse_show_ip_bgp_vrf_all_json,
)
from lab_validation.parsers.arista.commands.evpn_routes import (
    parse_show_bgp_evpn_detail_json_communities,
    parse_show_bgp_evpn_json,
)
from lab_validation.parsers.arista.commands.interfaces import (
    parse_show_interfaces_json,
    parse_show_interfaces_switchport_json,
)
from lab_validation.parsers.arista.commands.ospf import (
    parse_show_ip_ospf_neighbor_json,
)
from lab_validation.parsers.arista.commands.routes import (
    parse_show_ip_route_vrf_all_json,
)
from lab_validation.parsers.arista.commands.vxlan import (
    parse_show_vxlan_flood_vtep_json,
    parse_show_vxlan_vni_json,
)
from lab_validation.parsers.arista.models.interfaces import AristaInterface
from lab_validation.parsers.arista.models.routes import (
    AristaBgpRoute,
    AristaEvpnRoute,
    AristaIpRoute,
)
from lab_validation.validators.utils.admin_states import compare_admin_state

from .batfish_models.bgp_session import BgpSessionState
from .batfish_models.igp_adjacency import IgpAdjacency
from .batfish_models.interface_properties import InterfaceProperties
from .batfish_models.routes import BgpRibRoute, EvpnRibRoute, MainRibRoute
from .batfish_models.runtime_data import InterfaceRuntimeData, NodeRuntimeData
from .batfish_models.vxlan import VxlanVniProperties
from .utils.bgp_sessions import compare_bgp_sessions
from .utils.igp_adjacencies import compare_igp_adjacencies, ospf_device_neighbors
from .utils.running_config import running_config_lines
from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# RFC 5549 unnumbered BGP: Arista reports the peer's IPv6 link-local as the
# next-hop (e.g. 'fe80::.../Et1') while Batfish models it with a synthetic
# IPv4 169.254.x.x address paired with the outgoing interface.
_IPV6_LINK_LOCAL_PREFIX = "fe80:"
_IPV4_LINK_LOCAL_PREFIX = "169.254."

# Arista interface name abbreviations used in IPv6 zone identifiers and CLI
# short forms. Used to normalize e.g. 'Et1' into the canonical 'Ethernet1'.
_ARISTA_IFACE_ABBREVIATIONS = {
    "Eth": "Ethernet",
    "Et": "Ethernet",
    "Lo": "Loopback",
    "Ma": "Management",
    "Po": "Port-Channel",
    "Vl": "Vlan",
}

# EOS main RIB route types (lowercased) for the OSPF subtypes, by Batfish name.
_EOS_OSPF_ROUTE_TYPES = {
    "ospfinterarea": "ospfIA",
    "ospfexternaltype1": "ospfE1",
    "ospfexternaltype2": "ospfE2",
}


# A standard community, a route target (extended community type 0x0002, 0x0102,
# or 0x0202), or a site of origin (0x0003, 0x0103, or 0x0203), as Batfish writes
# them.
_COMPARED_COMMUNITY = re.compile(r"\d+:\d+|(2|3|258|259|514|515):\d+L?:\d+L?")
# 'show bgp ipv4 unicast detail' also has large communities in a field.
_COMPARED_BGP_COMMUNITY = re.compile(
    rf"{_COMPARED_COMMUNITY.pattern}|large:\d+:\d+:\d+"
)


def _canonicalize_arista_interface(name: str) -> str:
    """Expand an abbreviated Arista interface name to its canonical form."""
    for prefix in sorted(_ARISTA_IFACE_ABBREVIATIONS, key=len, reverse=True):
        if (
            name.startswith(prefix)
            and len(name) > len(prefix)
            and not name[len(prefix)].isalpha()
        ):
            return _ARISTA_IFACE_ABBREVIATIONS[prefix] + name[len(prefix) :]
    return name


@attr.s(frozen=True, auto_attribs=True)
class _BatfishAddedAddresses:
    """Configuration for which Batfish gives an interface addresses that
    `show interfaces` does not list on it."""

    # `ip virtual-router address`
    virtual_router: frozenset[str] = frozenset()
    # The VRF's `ip address virtual source-nat` address, if the interface has
    # an `ip address virtual`.
    source_nat: str | None = None

    def prefixes(self, device_prefixes: Sequence[str]) -> set[str]:
        """The addresses Batfish may add to an interface with device_prefixes."""
        result = set()
        for address in self.virtual_router:
            ip = ipaddress.ip_address(address)
            # Batfish gives the address the length of the subnet it is in.
            for prefix in device_prefixes:
                subnet = ipaddress.ip_interface(prefix).network
                if ip in subnet:
                    result.add(f"{address}/{subnet.prefixlen}")
        if self.source_nat is not None:
            result.add(f"{self.source_nat}/32")
        return result


def _parse_batfish_added_addresses(
    config_lines: Sequence[str],
) -> dict[str, _BatfishAddedAddresses]:
    """The _BatfishAddedAddresses of each interface, by lowercased name."""
    source_nat: dict[str, str] = {}
    virtual_router: dict[str, set[str]] = {}
    vrfs: dict[str, str] = {}
    address_virtual: set[str] = set()
    interface: str | None = None
    for line in config_lines:
        if not line.startswith(" "):
            match = re.fullmatch(r"interface (\S+)", line)
            interface = match[1].lower() if match else None
            if match := re.fullmatch(
                r"ip address virtual source-nat (?:vrf (\S+) )?address ([\d.]+)", line
            ):
                source_nat[match[1] or "default"] = match[2]
        elif interface is None:
            continue
        elif match := re.fullmatch(r" +(?:ip )?vrf (?:forwarding )?(\S+)", line):
            vrfs[interface] = match[1]
        elif re.match(r" +ip address virtual ", line):
            address_virtual.add(interface)
        elif match := re.fullmatch(r" +ip virtual-router address ([\d.]+)", line):
            virtual_router.setdefault(interface, set()).add(match[1])
    return {
        name: _BatfishAddedAddresses(
            virtual_router=frozenset(virtual_router.get(name, ())),
            source_nat=(
                source_nat.get(vrfs.get(name, "default"))
                if name in address_virtual
                else None
            ),
        )
        for name in virtual_router.keys() | address_virtual
    }


def _split_ipv6_zone(nhip: str | None) -> tuple[str | None, str | None]:
    """Split an IPv6 address with an optional zone identifier.

    e.g. 'fe80::1%Et1' -> ('fe80::1', 'Ethernet1'); '10.0.0.1' -> ('10.0.0.1', None).
    """
    if nhip is None:
        return (None, None)
    ip, sep, zone = nhip.partition("%")
    if not sep:
        return (ip, None)
    return (ip, _canonicalize_arista_interface(zone))


def _is_rfc5549_unnumbered_match(
    arista_nhip: str | None,
    batfish_nhip: str | None,
) -> bool:
    """Return True if the device's IPv6 link-local next-hop matches Batfish's
    synthetic IPv4 link-local next-hop used for RFC 5549 unnumbered peering."""
    if not arista_nhip or not batfish_nhip:
        return False
    arista_ip, _ = _split_ipv6_zone(arista_nhip)
    return bool(
        arista_ip
        and arista_ip.lower().startswith(_IPV6_LINK_LOCAL_PREFIX)
        and batfish_nhip.startswith(_IPV4_LINK_LOCAL_PREFIX)
    )


class AristaValidator(VendorValidator):
    SHOW_ROUTE_FILENAME = "show_ip_route_vrf_all_|_json.txt"
    SHOW_ROUTE_FILENAME_TXT = "show_ip_route_vrf_all_|_json.json"
    SHOW_BGP_ROUTE_FILENAME = "show_ip_bgp_vrf_all_|_json.txt"
    SHOW_BGP_ROUTE_FILENAME_TXT = "show_ip_bgp_vrf_all_|_json.json"
    SHOW_BGP_DETAIL_FILENAME = "show_bgp_ipv4_unicast_detail_vrf_all_|_json.txt"
    SHOW_BGP_NEIGHBORS_FILENAME = "show_ip_bgp_neighbors_vrf_all_|_json.txt"
    SHOW_BGP_NEIGHBORS_FILENAME_TXT = "show_ip_bgp_neighbors_vrf_all_|_json.json"
    SHOW_INTERFACES_FILENAME = "show_interfaces_|_json.txt"
    SHOW_INTERFACES_FILENAME_TXT = "show_interfaces_|_json.json"
    SHOW_EVPN_FILENAME = "show_bgp_evpn_|_json.txt"
    SHOW_SWITCHPORT_FILENAME = "show_interfaces_switchport_|_json.txt"
    SHOW_SWITCHPORT_FILENAME_TXT = "show_interfaces_switchport_|_json.json"
    SHOW_EVPN_FILENAME_TXT = "show_bgp_evpn_|_json.json"
    # Collected since the EVPN comparison began to compare communities; older
    # labs do not have it, and their communities are not compared.
    SHOW_EVPN_DETAIL_FILENAME = "show_bgp_evpn_detail_|_json.txt"
    SHOW_VXLAN_VNI_FILENAME = "show_vxlan_vni_|_json.txt"
    SHOW_VXLAN_FLOOD_VTEP_FILENAME = "show_vxlan_flood_vtep_|_json.txt"
    SHOW_OSPF_NEIGHBOR_FILENAME = "show_ip_ospf_neighbor_|_json.txt"
    SHOW_OSPF_NEIGHBOR_FILENAME_TXT = "show_ip_ospf_neighbor_|_json.json"

    def __init__(self, device_path: str | Path) -> None:
        self.device_path = Path(device_path)

    def get_runtime_data(self) -> NodeRuntimeData:
        interfaces = self._parse_interfaces()
        return NodeRuntimeData(
            interfaces={
                iface.name: InterfaceRuntimeData(
                    bandwidth=iface.bandwidth, lineUp=iface.line, speed=None
                )
                for iface in interfaces
            }
        )

    def validate_main_rib_routes(
        self, routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        return self._validate_main_rib_routes(self._parse_routes(), routes)

    def validate_bgp_rib_routes(
        self, bgp_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        return AristaValidator._validate_bgp_rib_routes(
            self._parse_bgp_routes(), bgp_routes
        )

    def validate_bgp_sessions(
        self, sessions: Sequence[BgpSessionState]
    ) -> dict[Any, Any] | None:
        path = self._first_file(
            AristaValidator.SHOW_BGP_NEIGHBORS_FILENAME,
            AristaValidator.SHOW_BGP_NEIGHBORS_FILENAME_TXT,
        )
        if not path.is_file():
            return None
        neighbors = parse_show_ip_bgp_neighbors_vrf_all_json(path.read_text())
        if neighbors is None:
            return None
        device = [
            BgpSessionState(
                vrf=n.vrf,
                remote_ip=n.peer_address,
                established=n.state == "Established",
            )
            for n in neighbors
        ]
        return compare_bgp_sessions(device, sessions)

    def validate_igp_adjacencies(
        self, adjacencies: Sequence[IgpAdjacency]
    ) -> dict[Any, Any] | None:
        """Compares OSPF neighbors of every VRF with Batfish's ospfEdges."""
        path = self._first_file(
            AristaValidator.SHOW_OSPF_NEIGHBOR_FILENAME,
            AristaValidator.SHOW_OSPF_NEIGHBOR_FILENAME_TXT,
        )
        if not path.is_file():
            return None
        neighbors = parse_show_ip_ospf_neighbor_json(path.read_text())
        # EOS calls 2-Way "2Ways".
        device = ospf_device_neighbors(
            [
                (n.interface, n.address, "2Way" if n.state == "2Ways" else n.state)
                for n in neighbors
            ]
        )
        return compare_igp_adjacencies(
            device, [a for a in adjacencies if a.protocol == "OSPF"]
        )

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        return AristaValidator._compare_all_interfaces(
            self._parse_interfaces(),
            batfish_interfaces,
            self._parse_switchport_modes(),
            self._parse_configured_vlan_interfaces(),
            _parse_batfish_added_addresses(running_config_lines(self.device_path)),
        )

    def validate_evpn_rib_routes(
        self, evpn_routes: Sequence[EvpnRibRoute]
    ) -> dict[Any, Any]:
        return self._validate_evpn_rib_routes(self._parse_evpn_routes(), evpn_routes)

    def validate_vxlan_vni_properties(
        self, vnis: Sequence[VxlanVniProperties]
    ) -> dict[Any, Any] | None:
        """Compares Batfish's L2 VNIs with `show vxlan vni` and each L2 VNI's
        flood list with the VTEPs `show vxlan flood vtep` lists for its VLAN.

        None (the test skips) when either output was not collected or the
        device has no L2 VNI.
        """
        vni_path = self.device_path / AristaValidator.SHOW_VXLAN_VNI_FILENAME
        flood_path = self.device_path / AristaValidator.SHOW_VXLAN_FLOOD_VTEP_FILENAME
        if not vni_path.is_file() or not flood_path.is_file():
            return None
        device_vnis = parse_show_vxlan_vni_json(vni_path.read_text())
        if not device_vnis:
            return None
        flood_by_vlan = parse_show_vxlan_flood_vtep_json(flood_path.read_text())
        return AristaValidator._validate_vxlan_vni_properties(
            device_vnis, flood_by_vlan, vnis
        )

    @staticmethod
    def _validate_vxlan_vni_properties(
        device_vnis: dict[int, int],
        flood_by_vlan: dict[int, frozenset[str]],
        vnis: Sequence[VxlanVniProperties],
    ) -> dict[Any, Any]:
        """Failures keyed by VNI.

        Each L2 VNI of the device should be in Batfish with the same VLAN and
        flood to the VTEPs the device floods its VLAN to (none when the
        device does not list the VLAN). Batfish should have no L2 VNI the
        device does not.
        """
        batfish = {v.vni: v for v in vnis if v.vlan is not None}
        failures: dict[Any, Any] = {}
        for vni, vlan in sorted(device_vnis.items()):
            bf_vni = batfish.get(vni)
            if bf_vni is None:
                failures[vni] = "VNI missing in Batfish"
                continue
            diff: dict[str, Any] = {}
            if bf_vni.vlan != vlan:
                diff["vlan"] = {"device": vlan, "batfish": bf_vni.vlan}
            device_list = flood_by_vlan.get(vlan, frozenset())
            if bf_vni.vtep_flood_list is None:
                diff["vtep_flood_list"] = {
                    "device": sorted(device_list),
                    "batfish": f"multicast group {bf_vni.multicast_group}",
                }
            elif bf_vni.vtep_flood_list != device_list:
                diff["vtep_flood_list"] = {
                    "device": sorted(device_list),
                    "batfish": sorted(bf_vni.vtep_flood_list),
                }
            if diff:
                failures[vni] = diff
        for vni in sorted(set(batfish) - set(device_vnis)):
            failures[vni] = {"device": "not an L2 VNI", "batfish": "L2 VNI"}
        return failures

    def _validate_main_rib_routes(
        self,
        arista_routes: Sequence[AristaIpRoute],
        batfish_routes: Sequence[MainRibRoute],
    ) -> dict[Any, Any]:
        validate_routes = [
            r
            for r in arista_routes
            # skip connected route management interface
            if r.next_hop_int is None or not r.next_hop_int.startswith("Management")
        ]

        matched_routes = match_pairs(
            validate_routes,
            batfish_routes,
            # Next hops resolve through all routes, including those not compared.
            functools.partial(
                AristaValidator._diff_routes_cost, device_routes=arista_routes
            ),
        )

        return matched_pairs_to_failures(matched_routes)

    @staticmethod
    def _diff_routes_cost(
        arista_route: AristaIpRoute,
        batfish_route: MainRibRoute,
        device_routes: Sequence[AristaIpRoute] = (),
    ) -> CostResult:
        if arista_route.network != batfish_route.network:
            return [("network", math.inf)]
        if arista_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]

        cost = []

        arista_protocol: str = arista_route.protocol.lower()
        cost += AristaValidator.compute_protocol_cost(
            arista_protocol, batfish_route.protocol
        )
        cost += AristaValidator.compute_next_hop_cost(
            arista_route, batfish_route.next_hop, device_routes
        )

        # EOS reports directly-connected OSPF neighbor routes (e.g., on unnumbered p2p links)
        # with no preference, metric, or next-hop IP. Skip those comparisons when all are absent.
        _directly_connected = (
            arista_route.preference is None
            and arista_route.metric is None
            and arista_route.next_hop_ip is None
            and arista_protocol == "ospf"
        )

        arista_preference = arista_route.preference
        if arista_preference is None:
            if arista_protocol == "connected":
                arista_preference = 0
            if arista_protocol in ("static", "droproute"):
                arista_preference = 1
            if arista_protocol == "bgpaggregate":
                # local BGP route admin distance
                arista_preference = 200

        if not _directly_connected and arista_preference != batfish_route.admin:
            cost.append(("admin", 2.0))

        if not _directly_connected:
            arista_metric = 0 if arista_route.metric is None else arista_route.metric
            if arista_metric != batfish_route.metric:
                cost.append(("metric", 1.0))

        return cost

    @staticmethod
    def compute_protocol_cost(
        arista_protocol: str, batfish_protocol: str
    ) -> CostResult:
        """Computes the cost related to protocol differences in Main RIB."""
        arista_protocol = _EOS_OSPF_ROUTE_TYPES.get(arista_protocol, arista_protocol)
        if arista_protocol == batfish_protocol:
            return []

        if arista_protocol == "ebgp" and batfish_protocol == "bgp":
            return []

        if arista_protocol == "bgpaggregate" and batfish_protocol == "aggregate":
            return []

        # EOS reports a `ip route <prefix> Null0` static as routeType
        # "dropRoute" (no vias). Batfish models it as a static route with a
        # discard next hop. Treat them as the same protocol.
        if arista_protocol == "droproute" and batfish_protocol == "static":
            return []

        if "bgp" in arista_protocol and "bgp" in batfish_protocol:
            # One is ebgp and another is ibgp
            return [("bgp subtype", 1.0)]

        if arista_protocol.startswith("ospf") and batfish_protocol.startswith("ospf"):
            return [("ospf subtype", 1.0)]

        # Protocols are incompatible.
        return [("protocol", math.inf)]

    @staticmethod
    def compute_next_hop_cost(
        arista_route: AristaIpRoute,
        next_hop: NextHop,
        device_routes: Sequence[AristaIpRoute] = (),
    ) -> CostResult:
        """Computes the cost related to next hops."""
        if isinstance(next_hop, NextHopVtep):
            if not arista_route.vni or not arista_route.vtep_ip:
                return [("asymmetric vtep", 10.0)]
            cost = []
            if arista_route.vni != next_hop.vni:
                cost.append(("vni", 1.0))
            if arista_route.vtep_ip != next_hop.vtep:
                cost.append(("vtep", 1.0))
            return cost
        elif arista_route.vni or arista_route.vtep_ip:
            return [("asymmetric vtep", 10.0)]

        if arista_route.next_hop_int == "Null0" and isinstance(
            next_hop, NextHopDiscard
        ):
            return []
        if arista_route.next_hop_int == "Null0" or isinstance(next_hop, NextHopDiscard):
            # Only one null routed
            return [("asymmetric null route", 10.0)]

        if isinstance(next_hop, NextHopIp):
            if arista_route.protocol == "static":
                # EOS prints the resolved next hop, Batfish the configured one.
                if AristaValidator._resolves_to(
                    arista_route, next_hop.ip, device_routes
                ):
                    return []
                return [("nhip", 1.0)]
            if arista_route.next_hop_ip == next_hop.ip:
                return []
            return [("nhip", 1.0)]

        if isinstance(next_hop, NextHopInterface):
            cost = []
            if not arista_route.next_hop_int:
                cost.append(("asymmetric nhint", 5.0))
            elif arista_route.next_hop_int.lower() != next_hop.interface.lower():
                cost.append(("nhint", 5.0))
            if (
                next_hop.ip
                and arista_route.next_hop_ip is not None
                and next_hop.ip != arista_route.next_hop_ip
                and not _is_rfc5549_unnumbered_match(
                    arista_route.next_hop_ip, next_hop.ip
                )
            ):
                cost.append(("nhip", 1.0))
            return cost

        if isinstance(next_hop, NextHopVrf):
            if arista_route.egress_vrf != next_hop.vrf:
                return [("next_hop_vrf", 5.0)]
            return []

        raise ValueError("Unsupported next hop " + repr(next_hop))

    @staticmethod
    def _resolves_to(
        static_route: AristaIpRoute,
        next_hop_ip: str,
        device_routes: Sequence[AristaIpRoute],
    ) -> bool:
        """Whether the device resolves next_hop_ip to this via of static_route.

        The longest match is taken among the device's other prefixes in the
        same VRF.
        """
        ip = ipaddress.ip_address(next_hop_ip)
        covering = [
            (ipaddress.ip_network(r.network).prefixlen, r)
            for r in device_routes
            if r.vrf == static_route.vrf
            and r.network != static_route.network
            and ip in ipaddress.ip_network(r.network)
        ]
        if not covering:
            return False
        longest = max(length for length, _ in covering)
        return any(
            static_route.next_hop_int == r.next_hop_int
            and static_route.next_hop_ip
            == (next_hop_ip if r.protocol == "connected" else r.next_hop_ip)
            for length, r in covering
            if length == longest
        )

    def _first_file(self, json_filename: str, txt_filename: str) -> Path:
        """Returns the path of the first file that exists."""
        json_path = self.device_path / json_filename
        txt_path = self.device_path / txt_filename
        return json_path if json_path.is_file() else txt_path

    def _parse_routes(self) -> Sequence[AristaIpRoute]:
        show_route_path = self._first_file(
            AristaValidator.SHOW_ROUTE_FILENAME, AristaValidator.SHOW_ROUTE_FILENAME_TXT
        )

        if not show_route_path.is_file():
            return []

        with open(show_route_path) as fp:
            routes_text = fp.read()
        return parse_show_ip_route_vrf_all_json(routes_text)

    def _parse_bgp_routes(self) -> Sequence[AristaBgpRoute]:
        show_bgp_route_path = self._first_file(
            AristaValidator.SHOW_BGP_ROUTE_FILENAME,
            AristaValidator.SHOW_BGP_ROUTE_FILENAME_TXT,
        )

        if not show_bgp_route_path.is_file():
            return []

        with open(show_bgp_route_path) as fp:
            routes_text = fp.read()
        communities = None
        detail_path = self.device_path / AristaValidator.SHOW_BGP_DETAIL_FILENAME
        if detail_path.is_file():
            communities = parse_show_bgp_ipv4_unicast_detail_vrf_all_json_communities(
                detail_path.read_text()
            )
        return parse_show_ip_bgp_vrf_all_json(routes_text, communities)

    @staticmethod
    def _validate_bgp_rib_routes(
        arista_routes: Sequence[AristaBgpRoute],
        batfish_routes: Sequence[BgpRibRoute],
    ) -> dict[Any, Any]:
        # For now, drop non-best-path routes. EOS also flags paths that tie
        # each other as ECMP when the head of their group is not in use.
        unused_ecmp = {
            (r.vrf, r.network)
            for r in arista_routes
            if r.is_ecmp_head
            and not AristaValidator.is_best_bgp_route(attr.evolve(r, is_ecmp=False))
        }
        validate_routes = [
            r
            for r in arista_routes
            if AristaValidator.is_best_bgp_route(r)
            and not (r.is_ecmp and (r.vrf, r.network) in unused_ecmp)
        ]

        matched_routes = match_pairs(
            validate_routes,
            batfish_routes,
            AristaValidator._diff_bgp_routes_cost,
        )

        # EOS can list a path once for each source it has, e.g. each EVPN
        # route server and RD, or a `network` statement and redistribution.
        # Batfish keeps one of the copies.
        def path(r: AristaBgpRoute) -> AristaBgpRoute:
            return attr.evolve(r, is_active=False, is_ecmp_head=False, communities=None)

        matched = {
            path(device)
            for device, batfish, cost in matched_routes
            if device is not None and batfish is not None and not cost
        }
        return matched_pairs_to_failures(
            [
                (device, batfish, cost)
                for device, batfish, cost in matched_routes
                if device is None or batfish is not None or path(device) not in matched
            ]
        )

    # visible for testing
    @staticmethod
    def is_best_bgp_route(r: AristaBgpRoute) -> bool:
        # In presence of ECMP, Arista marks only one as active and others as ecmp
        # routeBestInactive is equivalent to Cisco's RIB failure: this is the best
        # BGP route, but there's a better main RIB route.
        return r.is_active or r.is_ecmp or r.not_installed_reason == "routeBestInactive"

    @staticmethod
    def _diff_bgp_routes_cost(
        arista_route: AristaBgpRoute,
        batfish_route: BgpRibRoute,
    ) -> CostResult:
        if arista_route.network != batfish_route.network:
            return [("network", math.inf)]
        if arista_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]

        cost = []

        if arista_route.origin_protocol is not None:
            cost += AristaValidator._compute_bgp_protocol_cost(
                arista_route.origin_protocol, batfish_route.protocol
            )

        if arista_route.origin_type != batfish_route.origin_type:
            cost.append(("origin_type", 1.0))

        cost += AristaValidator._compute_bgp_next_hop_cost(
            arista_route, batfish_route.next_hop
        )

        arista_metric = 0 if arista_route.metric is None else arista_route.metric
        accepted_metrics = {arista_metric}
        # Older EOS (4.21, 4.23) shows metric 1 for a locally-originated
        # non-/32 path and advertises it with metric 0. EOS 4.36 shows no
        # implicit metric (eos_bgp_local_origin_med). A route-map that sets
        # metric 1 on such a path looks the same in the older output.
        if (
            arista_metric == 1
            and AristaValidator._is_locally_originated(arista_route)
            and not arista_route.network.endswith("/32")
        ):
            accepted_metrics.add(0)
        if batfish_route.metric not in accepted_metrics:
            cost.append(("metric", 1.0))

        if batfish_route.local_preference not in AristaValidator._accepted_local_prefs(
            arista_route
        ):
            cost.append(("local preference", 1.0))

        if batfish_route.weight != arista_route.weight:
            cost.append(("weight", 1.0))

        if batfish_route.as_path != arista_route.as_path:
            cost.append(("as path", 1.0))

        if arista_route.communities is not None and arista_route.communities != {
            c for c in batfish_route.communities if _COMPARED_BGP_COMMUNITY.fullmatch(c)
        }:
            cost.append(("communities", 1.0))

        return cost

    @staticmethod
    def _compute_bgp_next_hop_cost(
        arista_route: AristaBgpRoute, next_hop: NextHop
    ) -> CostResult:
        arista_ip, arista_zone = _split_ipv6_zone(arista_route.next_hop_ip)

        if isinstance(next_hop, NextHopDiscard):
            if arista_route.next_hop_ip is None:
                return []
            return [("nhip", 1.0)]

        if isinstance(next_hop, NextHopIp):
            if arista_ip == next_hop.ip:
                return []
            if _is_rfc5549_unnumbered_match(arista_route.next_hop_ip, next_hop.ip):
                return []
            return [("nhip", 1.0)]

        if isinstance(next_hop, NextHopInterface):
            cost: CostResult = []
            if arista_ip != next_hop.ip:
                if not _is_rfc5549_unnumbered_match(
                    arista_route.next_hop_ip, next_hop.ip
                ):
                    cost.append(("nhip", 1.0))
            if arista_zone is not None and next_hop.interface:
                if arista_zone.lower() != next_hop.interface.lower():
                    cost.append(("nhint", 5.0))
            return cost

        if isinstance(next_hop, NextHopVtep):
            if arista_ip == next_hop.vtep:
                return []
            return [("nhip", 1.0)]

        raise ValueError("Unsupported next hop " + repr(next_hop))

    @staticmethod
    def _compute_bgp_protocol_cost(
        arista_protocol: str, batfish_protocol: str
    ) -> CostResult:
        if arista_protocol == batfish_protocol:
            return []
        return [("bgp subtype", 1.0)]

    def _parse_interfaces(self) -> Sequence[AristaInterface]:
        show_interfaces_path = self._first_file(
            AristaValidator.SHOW_INTERFACES_FILENAME,
            AristaValidator.SHOW_INTERFACES_FILENAME_TXT,
        )

        if not show_interfaces_path.is_file():
            return []

        with open(show_interfaces_path) as fp:
            interfaces_text = fp.read()
        return parse_show_interfaces_json(interfaces_text)

    def _parse_switchport_modes(self) -> dict[str, str] | None:
        """Switchport mode per interface, or None if the lab did not collect it."""
        path = self._first_file(
            AristaValidator.SHOW_SWITCHPORT_FILENAME,
            AristaValidator.SHOW_SWITCHPORT_FILENAME_TXT,
        )
        if not path.is_file():
            return None
        with open(path) as fp:
            return parse_show_interfaces_switchport_json(fp.read())

    def _parse_configured_vlan_interfaces(self) -> frozenset[str]:
        """Lowercased names of the VLAN interfaces in the running config."""
        return frozenset(
            match[1].lower()
            for line in running_config_lines(self.device_path)
            if (match := re.fullmatch(r"interface (Vlan\d+)", line))
        )

    @staticmethod
    def _compare_all_interfaces(
        arista_interfaces: Sequence[AristaInterface],
        batfish_interfaces: Sequence[InterfaceProperties],
        switchport_modes: dict[str, str] | None = None,
        configured_vlans: AbstractSet[str] = frozenset(),
        added_addresses: Mapping[str, _BatfishAddedAddresses] | None = None,
    ) -> dict[Any, Any]:
        diffs: dict[Any, Any] = {}
        batfish_index = {i.name.lower(): i for i in batfish_interfaces}
        real_index = {i.name.lower(): i for i in arista_interfaces}
        for name in batfish_index.keys() - real_index.keys():
            diffs[name] = f"Extra interface in Batfish: {batfish_index[name]}"
        for name, arista_if in real_index.items():
            # excluding below interfaces & reasons
            # vxlan: Batfish does not create this interface
            if name.startswith("vxlan"):
                continue
            # management: Batfish deactivates mgmt interfaces, so only the
            # admin state is compared.
            if name.startswith("management"):
                if name in batfish_index:
                    diff = compare_admin_state(arista_if.admin_up, batfish_index[name])
                    if diff:
                        diffs[name] = diff
                continue
            # EOS creates VLAN interfaces of its own for L3 VNIs, which are in
            # neither the running config nor Batfish.
            if (
                name.startswith("vlan")
                and name not in batfish_index
                and name not in configured_vlans
            ):
                continue
            if name not in batfish_index:
                diffs[name] = f"Missing interface in Batfish: {arista_if}"
                continue
            diff = AristaValidator._compare_interface(
                arista_if,
                batfish_index[name],
                (added_addresses or {}).get(name, _BatfishAddedAddresses()),
            )
            if switchport_modes is not None:
                # EOS lists only switchports; any other interface is mode NONE.
                device_mode = {k.lower(): v for k, v in switchport_modes.items()}.get(
                    name, "NONE"
                )
                batfish_mode = str(batfish_index[name].switchport_mode or "NONE")
                if batfish_mode.upper() != device_mode:
                    diff["switchport_mode"] = (
                        f"Batfish: {batfish_mode}, Arista: {device_mode}"
                    )
            if diff:
                diffs[name] = diff
        return diffs

    @staticmethod
    def _compare_interface(
        arista_interface: AristaInterface,
        batfish_if: InterfaceProperties,
        added_addresses: _BatfishAddedAddresses,
    ) -> dict[str, str]:
        diff = {}

        if batfish_if.active != arista_interface.line:
            diff["active"] = (
                f"Batfish: {batfish_if.active}, Arista: {arista_interface.line}"
            )
        diff.update(compare_admin_state(arista_interface.admin_up, batfish_if))

        device = set(arista_interface.prefixes)
        batfish = set(batfish_if.all_prefixes)
        allowed = device | added_addresses.prefixes(arista_interface.prefixes)
        if not device <= batfish <= allowed:
            diff["ipv4 address"] = (
                f"Batfish: {sorted(batfish)}, Arista: {sorted(device)}"
            )

        # bandwidth reported in GNS3 for Arista is not accurate, so we ignore it
        # arista_bw = arista_interface.bandwidth
        # if batfish_if.bandwidth != arista_bw:
        #     diff["bandwidth"] = f"Batfish: {batfish_if.bandwidth}, Arista: {arista_bw}"

        # Ignoring MTU as Batfish does not model it correctly
        # if batfish_if.mtu != arista_interface.mtu:
        #     diff["mtu"] = f"Batfish: {batfish_if.mtu}, Arista: {arista_interface.mtu}"

        return diff

    def _parse_evpn_routes(self) -> Sequence[AristaEvpnRoute]:
        show_evpn_route_path = self._first_file(
            AristaValidator.SHOW_EVPN_FILENAME, AristaValidator.SHOW_EVPN_FILENAME_TXT
        )

        if not show_evpn_route_path.is_file():
            return []

        with open(show_evpn_route_path) as fp:
            text = fp.read()
        communities = None
        detail_path = self.device_path / AristaValidator.SHOW_EVPN_DETAIL_FILENAME
        if detail_path.is_file():
            communities = parse_show_bgp_evpn_detail_json_communities(
                detail_path.read_text()
            )
        return parse_show_bgp_evpn_json(text, communities)

    def _validate_evpn_rib_routes(
        self,
        arista_routes: Sequence[AristaEvpnRoute],
        batfish_routes: Sequence[EvpnRibRoute],
    ) -> dict[Any, Any]:
        validate_routes = [r for r in arista_routes if r.is_active]

        matched_routes = match_pairs(
            validate_routes,
            batfish_routes,
            AristaValidator._diff_evpn_routes_cost,
        )

        return matched_pairs_to_failures(matched_routes)

    @staticmethod
    def _accepted_local_prefs(
        arista_route: AristaBgpRoute | AristaEvpnRoute,
    ) -> set[int]:
        """The Batfish local preferences that match a BGP or EVPN path."""
        # EOS omits localPreference for locally-originated paths on newer
        # versions (4.36+ multi-agent), parsed as None. Older EOS (4.23
        # ribd) reports explicit 0. In both cases the effective local-pref
        # used on iBGP export is the BGP default 100 (see lab-validation#8
        # and private issue analysis). We treat None (field absent) as 100.
        # An explicit 0 on a locally-originated path (no next hop, empty AS
        # path) is also the RIB's stored value, not an effective one, so it
        # matches either 0 or 100 in Batfish. An explicit 0 on a received
        # path is compared as-is. A route-map that sets local-preference 0
        # on a local path is indistinguishable from the default here (see
        # #8).
        local_pref = (
            arista_route.local_preference
            if arista_route.local_preference is not None
            else 100
        )
        if local_pref == 0 and AristaValidator._is_locally_originated(arista_route):
            return {0, 100}
        return {local_pref}

    @staticmethod
    def _is_locally_originated(
        arista_route: AristaBgpRoute | AristaEvpnRoute,
    ) -> bool:
        return arista_route.next_hop_ip is None and not arista_route.as_path

    @staticmethod
    def _diff_evpn_routes_cost(
        arista_route: AristaEvpnRoute,
        batfish_route: EvpnRibRoute,
    ) -> CostResult:
        if arista_route.network != batfish_route.network:
            return [("network", math.inf)]
        if arista_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]
        if batfish_route.route_distinguisher != arista_route.route_distinguisher:
            return [("route_distinguisher", math.inf)]

        cost = []

        if arista_route.origin_protocol is not None:
            cost += AristaValidator._compute_bgp_protocol_cost(
                arista_route.origin_protocol, batfish_route.protocol
            )

        cost += AristaValidator._compute_evpn_next_hop_cost(
            arista_route, batfish_route.next_hop
        )

        if batfish_route.local_preference not in AristaValidator._accepted_local_prefs(
            arista_route
        ):
            cost.append(("local_preference", 1.0))

        if batfish_route.as_path != arista_route.as_path:
            cost.append(("as_path", 1.0))

        # EOS prints no MED for a path without one, which Batfish gives
        # metric 0, as the BGP RIB comparison does (so the two cannot be told
        # apart).
        if batfish_route.metric != (arista_route.med or 0):
            cost.append(("metric", 1.0))

        if batfish_route.origin_type.lower() != arista_route.origin.lower():
            cost.append(("origin_type", 1.0))

        if arista_route.communities is not None and arista_route.communities != {
            c for c in batfish_route.communities if _COMPARED_COMMUNITY.fullmatch(c)
        }:
            cost.append(("communities", 1.0))

        return cost

    @staticmethod
    def _compute_evpn_next_hop_cost(
        arista_route: AristaEvpnRoute, next_hop: NextHop
    ) -> CostResult:
        if isinstance(next_hop, NextHopDiscard):
            if arista_route.next_hop_ip is None:
                return []
            return [("next_hop_ip", 10.0)]

        if isinstance(next_hop, (NextHopIp, NextHopInterface)):
            if arista_route.next_hop_ip == next_hop.ip:
                return []
            return [("next_hop_ip", 10.0)]

        if isinstance(next_hop, NextHopVtep):
            if arista_route.next_hop_ip == next_hop.vtep:
                return []
            return [("next_hop_ip", 10.0)]

        raise ValueError("Unsupported next hop " + repr(next_hop))
