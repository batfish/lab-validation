import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from os import PathLike, path
from pathlib import Path
from typing import (
    AbstractSet,
    Any,
)

import attr
from pybatfish.datamodel.route import (
    NextHop,
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVtep,
)

from lab_validation.parsers.junos.commands.bgp_neighbors import (
    parse_show_bgp_neighbor_display_json,
)
from lab_validation.parsers.junos.commands.bgp_routes import (
    parse_show_route_protocol_bgp_display_json,
    parse_show_route_protocol_bgp_evpn_communities,
)
from lab_validation.parsers.junos.commands.filters import (
    JunosAppliedFilter,
    parse_show_interfaces_filters_json,
)
from lab_validation.parsers.junos.commands.interfaces import parse_show_interfaces_json
from lab_validation.parsers.junos.commands.isis import (
    JunosIsisInterfaceLevel,
    parse_show_isis_interface_detail_json,
)
from lab_validation.parsers.junos.commands.ospf import (
    parse_show_ospf_neighbor_display_json,
)
from lab_validation.parsers.junos.commands.routes import (
    parse_show_route_display_json,
    parse_show_route_evpn_display_json,
    parse_show_route_evpn_ethernet_segment_display_json,
    parse_show_route_evpn_extensive_originated_as_paths,
    parse_show_route_evpn_inclusive_multicast_display_json,
)
from lab_validation.parsers.junos.commands.spanning_tree import (
    parse_show_spanning_tree_interface_detail_json,
)
from lab_validation.parsers.junos.commands.vlans import (
    parse_show_bridge_domain_json,
    parse_show_vlans_json,
    parse_show_vlans_names_json,
)
from lab_validation.parsers.junos.models.interfaces import JunosInterface
from lab_validation.parsers.junos.models.routes import (
    JunosBgpRoute,
    JunosEvpnEthernetSegmentRoute,
    JunosEvpnInclusiveMulticastRoute,
    JunosEvpnRoute,
    JunosMainRibRoute,
)
from lab_validation.parsers.junos.models.vlans import JunosVlan, JunosVlanName
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.runtime_data import (
    InterfaceRuntimeData,
    NodeRuntimeData,
)
from lab_validation.validators.batfish_models.undefined_references import (
    UndefinedReference,
)
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.utils.admin_states import compare_admin_state
from lab_validation.validators.utils.running_config import junos_config_lines

from .utils.bgp_sessions import compare_bgp_sessions
from .utils.igp_adjacencies import compare_igp_adjacencies, ospf_device_neighbors
from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# Batfish's JuniperStructureType names for firewall filters.
_FIREWALL_FILTER = "firewall filter"
_FIREWALL_INET6_FILTER = "firewall family inet6 filter"
# Batfish's JuniperStructureType name for a VLAN under the global `vlans`,
# the type that a unit's `vlan members <name>` refers to.
_VLAN = "vlan"
# Its names for a VLAN of a mac-vrf or virtual-switch routing instance.
_INSTANCE_VLANS = ("mac-vrf vlan", "virtual-switch vlan")

# A ge/xe/et port, optionally channelized.
_PHYSICAL_PORT = re.compile(r"(?:ge|xe|et)-\d+/\d+/\d+(?::\d+)?")

# A description that is only the first byte of a UTF-8 character, as the parser
# renders it. Junos stores this when it rejects a non-ASCII character outside
# quotes, and Batfish leaves such a description unset.
_LONE_LEAD_BYTE = re.compile(r"\\x(?:c[2-9a-f]|[de][0-9a-f]|f[0-4])")

# Interfaces that Junos lists with no configuration and that people also
# configure.
_CONFIGURABLE_PREFIXES = ("lt-", "gr-", "ip-", "irb", "st0")

# A `display set` line that sets something in a unit of an interface.
_SET_UNIT = re.compile(
    r"set (?P<path>(?:logical-systems \S+ )?interfaces (?P<name>\S+) "
    r"unit (?P<unit>\d+))(?: .*)?"
)


class JunosValidator(VendorValidator):
    SHOW_ROUTE_FILENAME = "show_route_|_display_json.txt"
    SHOW_BGP_ROUTE_DETAIL_FILENAME = "show_route_protocol_bgp_detail_|_display_json.txt"
    SHOW_BGP_ROUTE_FILENAME = "show_route_protocol_bgp_|_display_json.txt"
    # Collected only by labs that ask for it in checks.yaml's `collect:`.
    SHOW_EVPN_ROUTE_EXTENSIVE_FILENAME = (
        "show_route_table_bgp.evpn.0_extensive_|_display_json.txt"
    )
    SHOW_INTERFACE_FILENAME = "show_interfaces_|_display_json.txt"
    SHOW_STP_INTERFACE_FILENAME = (
        "show_spanning-tree_interface_detail_|_display_json.txt"
    )
    SHOW_ISIS_INTERFACE_FILENAME = "show_isis_interface_detail_|_display_json.txt"
    SHOW_INTERFACES_FILTERS_FILENAME = "show_interfaces_filters_|_display_json.txt"
    # vJunos-router's and vJunos-switch's commands for the ports of each VLAN.
    SHOW_BRIDGE_DOMAIN_FILENAME = "show_bridge_domain_|_display_json.txt"
    SHOW_VLANS_FILENAME = "show_vlans_|_display_json.txt"

    def __init__(self, device_path: PathLike) -> None:
        self.device_path: PathLike = device_path

    def get_runtime_data(self) -> NodeRuntimeData:
        real_interfaces: Sequence[JunosInterface] = self._parse_interface()
        return NodeRuntimeData(
            interfaces=JunosValidator.get_interface_runtime_data(real_interfaces)
        )

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        real_routes = [r for r in self._parse_routes() if not filter_route(r)]

        # Batfish creates local discard /32 routes for deactivated interfaces
        # (management or otherwise). The device has a Local Reject route for
        # some of them and no route for the others.
        local_rejects = {
            (r.vrf, r.network)
            for r in real_routes
            if r.protocol == "Local" and r.nh_type == "Reject"
        }
        batfish_routes = [
            r
            for r in batfish_routes
            if not _is_local_discard_host_route(r)
            or (r.vrf, r.network) in local_rejects
        ]
        real_routes = _merge_underlay_ecmp(real_routes, batfish_routes)
        real_routes = self._add_bgp_tags(real_routes)

        matched_routes = match_pairs(
            real_routes,
            batfish_routes,
            _routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    def validate_igp_adjacencies(
        self, adjacencies: Sequence[IgpAdjacency]
    ) -> dict[Any, Any] | None:
        """Compares OSPF neighbors that are Full with Batfish's ospfEdges in
        VRF "default": "show ospf neighbor" lists the master instance only.

        Batfish also has edges for "protocols ospf3 realm ipv4-unicast",
        whose neighbors that command does not list. They are left out on an
        interface that has an OSPF3 route in inet.0 and no OSPF neighbor.
        """
        neighbors_path = path.join(
            self.device_path, "show_ospf_neighbor_|_display_json.txt"
        )
        if not path.isfile(neighbors_path):
            return None
        with open(neighbors_path) as fp:
            neighbors = parse_show_ospf_neighbor_display_json(fp.read())
        device = ospf_device_neighbors(
            [(n.interface, n.address, n.state) for n in neighbors]
        )
        realm_only = {
            r.next_hop_int
            for r in self._parse_routes()
            if r.protocol == "OSPF3" and r.vrf == "default" and ":" not in r.network
        } - {n.interface for n in neighbors}
        return compare_igp_adjacencies(
            device,
            [
                a
                for a in adjacencies
                if a.protocol == "OSPF"
                and a.vrf == "default"
                and a.interface not in realm_only
            ],
        )

    def validate_bgp_sessions(
        self, sessions: Sequence[BgpSessionState]
    ) -> dict[Any, Any] | None:
        neighbors_path = path.join(
            self.device_path, "show_bgp_neighbor_|_display_json.txt"
        )
        if not path.isfile(neighbors_path):
            return None
        with open(neighbors_path) as fp:
            neighbors = parse_show_bgp_neighbor_display_json(fp.read())
        device = [
            BgpSessionState(
                vrf=n.vrf,
                remote_ip=n.peer_address,
                established=n.state == "Established",
            )
            for n in neighbors
        ]
        return compare_bgp_sessions(device, sessions)

    def validate_bgp_rib_routes(
        self, batfish_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        # Filter Batfish VRF BGP routes that don't appear in device's
        # "show route protocol bgp": EVPN-leaked routes (ibgp in non-default
        # VRF with a VTEP next hop) and locally-originated routes from
        # connected subnets or static routes, such as those Batfish
        # redistributes into a VRF's BGP RIB to originate EVPN type 5 routes
        # (the device shows them as Static or Direct, not BGP). iBGP routes
        # learned from real sessions in a non-default instance are shown by
        # the device and kept.
        batfish_routes = [
            r
            for r in batfish_routes
            if not (
                r.vrf != "default"
                and (
                    (r.protocol == "ibgp" and isinstance(r.next_hop, NextHopVtep))
                    or r.origin_protocol == "connected"
                    or (r.protocol == "bgp" and r.origin_protocol == "static")
                )
            )
        ]
        return self._compare_all_bgp_routes(self._parse_bgp_routes(), batfish_routes)

    def validate_evpn_rib_routes(
        self, batfish_routes: Sequence[EvpnRibRoute]
    ) -> dict[Any, Any]:
        show_route_path = path.join(
            self.device_path, JunosValidator.SHOW_ROUTE_FILENAME
        )
        if not path.isfile(show_route_path):
            return {}
        # Type 1 and type 4 routes exist only for an Ethernet segment (an
        # interface with an `esi`, or the ESI Junos derives for EVPN-VXLAN);
        # they are compared apart from the other route types.
        failures: dict[Any, Any] = self._compare_evpn_ethernet_segment_routes(
            self._parse_evpn_ethernet_segment_routes(), batfish_routes
        )
        # Type 3 routes are compared apart too, and the Batfish routes that
        # match one are left out of the comparison of the other types, which
        # would report them as extra.
        type3_failures, type3_matched = self._compare_evpn_inclusive_multicast_routes(
            self._parse_evpn_inclusive_multicast_routes(), batfish_routes
        )
        failures.update(type3_failures)
        failures.update(
            self._compare_evpn_routes(
                self._parse_evpn_routes(),
                [r for r in batfish_routes if r not in type3_matched],
            )
        )
        return failures

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        real_interfaces = self._parse_interface()

        diffs: dict[Any, Any] = {}
        batfish_index = {i.name.lower(): i for i in batfish_interfaces}
        real_index = {i.name.lower(): i for i in real_interfaces}

        # Get the extra interfaces in Batfish
        for name in batfish_index.keys() - real_index.keys():
            # "show interfaces" lists only the ports the hardware has, but the
            # configuration may name others, e.g., a QFX factory default. A unit
            # missing from a port that the device does list is still reported.
            port = name.split(".")[0]
            if _PHYSICAL_PORT.fullmatch(port) and port not in real_index:
                continue
            diffs[name] = f"Extra interface in Batfish: {batfish_index[name]}"

        # Get the missing interfaces in Batfish
        missing_in_batfish = real_index.keys() - batfish_index.keys()
        # Junos can list lo0.0 when the configuration does not mention lo0, and
        # lists a unit of family aenet on each member of an aggregated
        # Ethernet bundle, which Batfish does not model as an interface.
        unconfigured = {
            name
            for name, iface in real_index.items()
            if (name == "lo0.0" and iface.addressless) or iface.lag_member
        }
        # Only these names need the configuration.
        configured = (
            self._parse_configured_tunnel_units()
            if any(n.startswith(_CONFIGURABLE_PREFIXES) for n in missing_in_batfish)
            else frozenset()
        )
        for name in missing_in_batfish:
            if not self._exclude_iface(
                name, missing_in_batfish, unconfigured, configured
            ):
                diffs[name] = f"Missing interface in Batfish: {real_index[name]}"

        # Get the diff for common interfaces
        vlans = self._parse_vlans()
        for name in real_index.keys() & batfish_index.keys():
            diff = JunosValidator._compare_interfaces(
                real_index[name], batfish_index[name], vni_ifaces, vlans
            )
            if diff:
                diffs[name] = diff

        # Edge ports of a spanning-tree protocol, which Batfish reports as
        # Spanning_Tree_Portfast of the interface the protocol names.
        for name, diff in JunosValidator._compare_stp_edge(
            self._parse_stp_edge(), batfish_index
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
            # The device names the port; Batfish may model the setting on
            # the port or on its units (where it puts the switchport).
            port = name.lower()
            bf_ifaces = [i for n, i in batfish_index.items() if n.split(".")[0] == port]
            if not bf_ifaces:
                # Reported as a missing interface, if it is one.
                continue
            bf_portfast = any(i.spanning_tree_portfast for i in bf_ifaces)
            if bf_portfast != is_edge:
                bf_values = ", ".join(
                    f"{i.name}={i.spanning_tree_portfast}"
                    for i in sorted(bf_ifaces, key=lambda i: i.name)
                )
                diffs[port] = {
                    "spanning_tree_portfast": (
                        f"Batfish: {bf_values}; JUNOS: edge={is_edge}"
                    )
                }
        return diffs

    def validate_undefined_references(
        self, references: Sequence[UndefinedReference]
    ) -> dict[Any, Any] | None:
        """Fails each VLAN Batfish reports undefined that `show vlans` lists,
        in any routing instance (a mac-vrf instance's VLANs included).

        Returns None when the lab did not collect `show vlans | display json`
        for the node (vJunos-switch only)."""
        vlans_path = path.join(self.device_path, JunosValidator.SHOW_VLANS_FILENAME)
        if not path.isfile(vlans_path):
            return None
        with open(vlans_path) as fp:
            vlans = parse_show_vlans_names_json(fp.read())
        return JunosValidator._compare_undefined_vlans(vlans, references)

    @staticmethod
    def _compare_undefined_vlans(
        vlans: Sequence[JunosVlanName],
        references: Sequence[UndefinedReference],
    ) -> dict[str, list[str]]:
        instances: dict[str, list[str]] = {}
        for v in vlans:
            instances.setdefault(v.name, []).append(v.instance)
        failures: dict[str, list[str]] = {}
        for ref in references:
            if ref.struct_type != _VLAN or ref.ref_name not in instances:
                continue
            failures.setdefault(ref.ref_name, []).append(
                f"Batfish: undefined {ref.struct_type} ({ref.context}), "
                "Junos: show vlans lists it in routing instance "
                + ", ".join(sorted(instances[ref.ref_name]))
            )
        return failures

    def validate_unused_structures(
        self, structures: Sequence[UnusedStructure]
    ) -> dict[Any, Any] | None:
        """Fails each firewall filter Batfish reports unused that
        `show interfaces filters` shows a logical interface applying, and each
        VLAN of a routing instance Batfish reports unused that `show vlans`
        lists with a member port.

        Returns None when the lab collected neither command for the node."""
        filters_path = path.join(
            self.device_path, JunosValidator.SHOW_INTERFACES_FILTERS_FILENAME
        )
        vlans_path = path.join(self.device_path, JunosValidator.SHOW_VLANS_FILENAME)
        if not path.isfile(filters_path) and not path.isfile(vlans_path):
            return None
        failures: dict[str, list[str]] = {}
        if path.isfile(filters_path):
            with open(filters_path) as fp:
                applied = parse_show_interfaces_filters_json(fp.read())
            failures.update(JunosValidator._compare_unused_filters(applied, structures))
        if path.isfile(vlans_path):
            with open(vlans_path) as fp:
                vlans = parse_show_vlans_names_json(fp.read())
            failures.update(JunosValidator._compare_unused_vlans(vlans, structures))
        return failures

    @staticmethod
    def _compare_unused_vlans(
        vlans: Sequence[JunosVlanName],
        structures: Sequence[UnusedStructure],
    ) -> dict[str, list[str]]:
        # Batfish names a routing instance's VLAN "<instance> <vlan>".
        by_name = {f"{v.instance} {v.name}": v for v in vlans if v.interfaces}
        failures: dict[str, list[str]] = {}
        for struct in structures:
            vlan = by_name.get(struct.struct_name)
            if struct.struct_type not in _INSTANCE_VLANS or vlan is None:
                continue
            failures.setdefault(struct.struct_name, []).append(
                f"Batfish: unused {struct.struct_type}, Junos: show vlans lists "
                f"{vlan.name} in routing instance {vlan.instance} with members "
                + ", ".join(sorted(vlan.interfaces))
            )
        return failures

    @staticmethod
    def _compare_unused_filters(
        applied: Sequence[JunosAppliedFilter],
        structures: Sequence[UnusedStructure],
    ) -> dict[str, list[str]]:
        # Batfish defines a filter under "firewall family inet6" as
        # FIREWALL_INET6_FILTER and one of any other family as FIREWALL_FILTER.
        by_type: dict[tuple[str, str], list[JunosAppliedFilter]] = {}
        for f in applied:
            struct_type = (
                _FIREWALL_INET6_FILTER if f.family == "inet6" else _FIREWALL_FILTER
            )
            by_type.setdefault((struct_type, f.name), []).append(f)
        failures: dict[str, list[str]] = {}
        for struct in structures:
            for f in by_type.get((struct.struct_type, struct.struct_name), []):
                failures.setdefault(struct.struct_name, []).append(
                    f"Batfish: unused {struct.struct_type}, "
                    f"Junos: applied to {f.interface} family {f.family} "
                    f"({f.direction})"
                )
        return failures

    def validate_isis_interface_timers(
        self, levels: Sequence[IsisInterfaceLevelTimers]
    ) -> dict[Any, Any] | None:
        isis_path = path.join(
            self.device_path, JunosValidator.SHOW_ISIS_INTERFACE_FILENAME
        )
        if not path.isfile(isis_path):
            return None
        with open(isis_path) as fp:
            real = parse_show_isis_interface_detail_json(fp.read())
        if not real:
            return None
        return JunosValidator._compare_isis_interface_timers(real, levels)

    @staticmethod
    def _compare_isis_interface_timers(
        real: Mapping[tuple[str, int], JunosIsisInterfaceLevel],
        levels: Sequence[IsisInterfaceLevelTimers],
    ) -> dict[str, dict[str, str]]:
        """For each interface level on which the device sends hellos, the
        hello interval and hold time it uses against Batfish's."""
        batfish = {(lvl.interface.lower(), lvl.level): lvl for lvl in levels}
        diffs: dict[str, dict[str, str]] = {}
        for (name, level), dev in sorted(real.items()):
            if dev.passive or dev.hello_interval is None:
                continue
            key = f"{name} level {level}"
            role = (
                "DIS"
                if dev.dis
                else "non-DIS"
                if dev.dis is False
                else "no DIS reported"
            )
            bf = batfish.get((name.lower(), level))
            if bf is None:
                diffs[key] = {"isis": f"Batfish: no IS-IS level {level}; JUNOS: {role}"}
                continue
            diff: dict[str, str] = {}
            if bf.hello_interval is None or float(bf.hello_interval) != (
                dev.hello_interval
            ):
                diff["hello_interval"] = (
                    f"Batfish: {bf.hello_interval}; "
                    f"JUNOS: {dev.hello_interval:g} ({role})"
                )
            if bf.hold_time != dev.hold_time:
                diff["hold_time"] = (
                    f"Batfish: {bf.hold_time}; JUNOS: {dev.hold_time} ({role})"
                )
            if diff:
                diffs[key] = diff
        return diffs

    def _parse_vlans(self) -> Sequence[JunosVlan] | None:
        """The device's VLANs, or None if the lab did not collect them."""
        for filename, parse in (
            (JunosValidator.SHOW_BRIDGE_DOMAIN_FILENAME, parse_show_bridge_domain_json),
            (JunosValidator.SHOW_VLANS_FILENAME, parse_show_vlans_json),
        ):
            vlans_path = path.join(self.device_path, filename)
            if path.isfile(vlans_path):
                with open(vlans_path) as fp:
                    return parse(fp.read())
        return None

    def _parse_stp_edge(self) -> Mapping[str, bool]:
        stp_path = path.join(
            self.device_path, JunosValidator.SHOW_STP_INTERFACE_FILENAME
        )
        if not path.isfile(stp_path):
            return {}
        with open(stp_path) as fp:
            return parse_show_spanning_tree_interface_detail_json(fp.read())

    def _parse_configured_tunnel_units(self) -> frozenset[str]:
        """Lowercased names of the active units of _CONFIGURABLE_PREFIXES
        interfaces that the configuration sets.

        A unit that comes only from an apply-group or an interface-range is
        not found.
        """
        lines = junos_config_lines(Path(self.device_path))
        deactivated = {
            line.removeprefix("deactivate ")
            for line in lines
            if line.startswith("deactivate ")
        }
        units = set()
        for line in lines:
            match = _SET_UNIT.fullmatch(line)
            if not match or not match["name"].startswith(_CONFIGURABLE_PREFIXES):
                continue
            words = match["path"].split()
            # The unit and each hierarchy above it, and the interface itself,
            # which a unit in a logical system also needs.
            hierarchies = {" ".join(words[: i + 1]) for i in range(len(words))}
            hierarchies.add(f"interfaces {match['name']}")
            if not hierarchies & deactivated:
                units.add(f"{match['name']}.{match['unit']}".lower())
        return frozenset(units)

    @staticmethod
    def _exclude_iface(
        iface_name: str,
        missing_in_batfish: set[str],
        unconfigured: AbstractSet[str] = frozenset(),
        configured: AbstractSet[str] = frozenset(),
    ) -> bool:
        # Junos reports many internal/pseudo interfaces that Batfish does not
        # model. Rather than enumerating every one, use prefix-based exclusion
        # to handle both existing (17.x) and newer (25.x) Junos versions.
        _EXCLUDE_PREFIXES = (
            "bme",  # backup mgmt for virtual chassis
            "cbp",  # customer backbone port
            "demux",  # demux interfaces (Junos 25.x+)
            "dsc",  # discard interface
            "em",  # management ethernet (many sub-interfaces)
            "esi",  # Ethernet Segment Interface (EVPN)
            "fti",  # flexible tunnel interface
            "fxp",  # management interface (vrnetlab/vMX)
            "gr-",  # GRE pseudo interface
            "gre",  # GMPLS control channel
            "ipip",  # IP-over-IP tunnel
            "ip-",  # IP-over-IP tunnel on a tunnel-services PIC
            "irb",  # integrated routing and bridging
            "jsrv",  # sFlow monitoring
            "lc-",  # line card internal
            "mif",  # management infrastructure filter
            "lsi",  # label switched interface (VPLS/MPLS)
            "lsq-",  # link services queuing (vSRX)
            "lt-",  # logical tunnel
            "mt-",  # multicast tunnel on a tunnel-services PIC
            "mtun",  # multicast tunnel
            "pd-",  # PIM de-encapsulation on a tunnel-services PIC
            "pe-",  # PIM encapsulation on a tunnel-services PIC
            "pfe-",  # RE-PFE internal communication
            "pfh-",  # PFE host processor
            "pimd",  # multicast PIM
            "pime",  # multicast PIM
            "pip0",  # provider instance port
            "pp0",  # PPP interface
            "rbeb",  # EVPN backbone edge bridge
            "sp-",  # adaptive services
            "st0",  # secure tunnel
            "tap",  # traffic mirroring
            "ud-",  # UDP tunnel on a tunnel-services PIC
            "ut-",  # unicast tunnel on a tunnel-services PIC
            "vt-",  # virtual loopback tunnel on a tunnel-services PIC
            "vme",  # virtual management ethernet
            "vtep",  # VXLAN tunnel endpoint
        )

        _EXCLUDE_EXACT = {
            "lo0.16384",  # internal loopback unit
            "lo0.16385",  # non-configurable router control traffic
            "lo0.32768",  # internal loopback unit (vSRX)
            "ppd0",  # PIM de-encapsulation (vSRX)
            "ppe0",  # PIM encapsulation (vSRX)
            # The physical VLAN interface vSRX always reports; a configured
            # vlan.N unit is still compared.
            "vlan",
        }

        excluded_exact = _EXCLUDE_EXACT | unconfigured
        if iface_name in excluded_exact:
            return True
        if iface_name in configured:
            return False
        if iface_name.startswith(_EXCLUDE_PREFIXES):
            return True

        # Batfish creates lo0 only when it is configured. Junos always reports it,
        # so skip it unless a configured unit is missing too.
        if iface_name == "lo0" and not any(
            n.startswith("lo0.") and n not in excluded_exact for n in missing_in_batfish
        ):
            return True

        # Unconfigured xe/ge/et interfaces get a .16386 default unit
        if iface_name.endswith(".16386") or f"{iface_name}.16386" in missing_in_batfish:
            return True

        # Interfaces with `vlan-tagging` get a .32767 unit for untagged control
        # traffic (e.g. LACP), which no configuration creates.
        if iface_name.endswith(".32767"):
            return True

        return False

    @staticmethod
    def _compare_interfaces(
        real_interface: JunosInterface,
        batfish_interface: InterfaceProperties,
        vni_ifaces: AbstractSet[str] = frozenset(),
        vlans: Sequence[JunosVlan] | None = None,
    ) -> dict[str, str]:
        diff = {}

        is_mgmt = batfish_interface.name.startswith(("em", "fxp"))
        # IRB interfaces backed by VXLAN VNIs are inactive pre-dataplane in
        # Batfish but come up once VXLAN tunnels establish on the real device.
        is_vni_predataplane = (
            not batfish_interface.active
            and real_interface.state.admin
            and real_interface.state.line
            and batfish_interface.name in vni_ifaces
        )
        if not is_mgmt and not is_vni_predataplane:
            if batfish_interface.active != (
                real_interface.state.admin and real_interface.state.line
            ):
                diff["active"] = (
                    f"Batfish: {batfish_interface.active}, JUNOS: admin={real_interface.state.admin} line={real_interface.state.line}"
                )

        # Only ports: a unit's admin state here is derived from its flags.
        if not is_mgmt and real_interface.interface_type == "Physical interface":
            diff.update(
                compare_admin_state(real_interface.state.admin, batfish_interface)
            )

        if real_interface.bandwidth is None:
            junos_bw = real_interface.speed
        else:
            junos_bw = real_interface.bandwidth

        if not is_mgmt and batfish_interface.bandwidth != junos_bw:
            # Skipping loopback interface bw: Junos sets it to `None` and batfish sets 1E12. So we already know it
            # will always disagree.
            if not (
                real_interface.name.startswith("lo0")
                and real_interface.bandwidth is None
            ):
                diff["bandwidth"] = (
                    f"Batfish: {batfish_interface.bandwidth}, JUNOS: {junos_bw}"
                )

        # The description from the port's own stanza or from an
        # interface-range it is a member of. Only ports: Junos reports a
        # unit's own description alone, while Batfish gives a unit with none
        # its port's description.
        if (
            not is_mgmt
            and real_interface.interface_type == "Physical interface"
            and batfish_interface.description != real_interface.description
            and not (
                batfish_interface.description is None
                and _LONE_LEAD_BYTE.fullmatch(real_interface.description or "")
            )
        ):
            diff["description"] = (
                f"Batfish: {batfish_interface.description!r}, JUNOS: {real_interface.description!r}"
            )

        # SNMP link up/down traps. Batfish has no property for them yet
        # (batfish/batfish#5686), and reports None. Junos sends them unless
        # `no-traps` is configured, so an interface is reported when the two
        # disagree, or when the device sends none and Batfish cannot say so.
        if not is_mgmt and real_interface.snmp_traps is not None:
            bf_traps = batfish_interface.snmp_traps
            if (bf_traps is None and not real_interface.snmp_traps) or (
                bf_traps is not None and bf_traps != real_interface.snmp_traps
            ):
                diff["snmp_traps"] = (
                    f"Batfish: {bf_traps}, JUNOS: {real_interface.snmp_traps}"
                )

        # MTU is compared on logical units with family inet only, as the
        # protocol MTU the device reports for that family ("Protocol inet,
        # MTU: ..."): that is the IP MTU, which Batfish's MTU of the unit
        # stands for. The physical port's MTU on Junos is the media MTU,
        # which counts the Ethernet header (1514 by default), and is not
        # compared. An irb unit's inet MTU is compared as any other unit's
        # (batfish/batfish#10798: with no mtu configured, vJunos gives some
        # irb units 1514 and others 1500).
        if (
            not is_mgmt
            and real_interface.inet_mtu is not None
            and batfish_interface.mtu != real_interface.inet_mtu
        ):
            diff["mtu"] = (
                f"Batfish: {batfish_interface.mtu}, JUNOS: inet MTU {real_interface.inet_mtu}"
            )

        if not is_mgmt and real_interface.switchport_mode is not None:
            bf_mode = batfish_interface.switchport_mode or "NONE"
            if bf_mode != real_interface.switchport_mode:
                diff["switchport_mode"] = (
                    f"Batfish: {bf_mode}, JUNOS: {real_interface.switchport_mode}"
                )

        if (
            vlans is not None
            and not is_mgmt
            and real_interface.switchport_mode in ("TRUNK", "ACCESS")
        ):
            diff.update(_compare_vlans(real_interface.name, batfish_interface, vlans))

        return diff

    @staticmethod
    def get_interface_runtime_data(
        interfaces: Sequence[JunosInterface],
    ) -> dict[str, InterfaceRuntimeData]:
        return {
            iface.name: InterfaceRuntimeData(
                bandwidth=iface.bandwidth, lineUp=iface.state.line, speed=iface.speed
            )
            for iface in interfaces
        }

    def _parse_routes(self) -> Sequence[JunosMainRibRoute]:
        show_route_path = path.join(
            self.device_path, JunosValidator.SHOW_ROUTE_FILENAME
        )

        if not path.isfile(show_route_path):
            return []

        with open(show_route_path) as fp:
            routes_text = fp.read()
        return parse_show_route_display_json(routes_text)

    def _add_bgp_tags(
        self, routes: Sequence[JunosMainRibRoute]
    ) -> list[JunosMainRibRoute]:
        """Sets the tags of BGP routes from the BGP detail output.

        `show route` omits them. A route in the detail output without a tag
        gets 0; a route that is not there keeps None.
        """
        detail_path = path.join(
            self.device_path, JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME
        )
        if not path.isfile(detail_path):
            return list(routes)
        tags = {
            (r.vrf, r.network): r.tag or 0
            for r in self._parse_bgp_routes()
            if r.is_active
        }
        return [
            attr.evolve(r, tag=tags.get((r.vrf, r.network)))
            if r.protocol == "BGP" and r.tag is None
            else r
            for r in routes
        ]

    def _parse_evpn_routes(self) -> Sequence[JunosEvpnRoute]:
        show_route_path = path.join(
            self.device_path, JunosValidator.SHOW_ROUTE_FILENAME
        )

        if not path.isfile(show_route_path):
            return []

        with open(show_route_path) as fp:
            routes_text = fp.read()
        return self._add_evpn_originated_as_paths(
            self._add_evpn_communities(parse_show_route_evpn_display_json(routes_text))
        )

    def _add_evpn_originated_as_paths(
        self, routes: Sequence[JunosEvpnRoute]
    ) -> Sequence[JunosEvpnRoute]:
        """Sets the AS path and origin of routes the device originates.

        `show route | display json` prints none for them, so they stay None
        (not compared) unless the lab collected
        `show route table bgp.evpn.0 extensive | display json`, which does.
        """
        extensive_path = path.join(
            self.device_path, JunosValidator.SHOW_EVPN_ROUTE_EXTENSIVE_FILENAME
        )
        if not path.isfile(extensive_path):
            return routes
        with open(extensive_path) as fp:
            as_paths = parse_show_route_evpn_extensive_originated_as_paths(fp.read())
        result = []
        for r in routes:
            key = (r.route_distinguisher, r.network)
            if r.as_path is None and key in as_paths:
                as_path, origin_type = as_paths[key]
                r = attr.evolve(r, as_path=as_path, origin_type=origin_type)
            result.append(r)
        return result

    def _add_evpn_communities(
        self, routes: Sequence[JunosEvpnRoute]
    ) -> Sequence[JunosEvpnRoute]:
        """Sets the communities of received routes from the BGP detail output.

        `show route` omits them. The detail output does not have the routes the
        device originates; those, and any route not there, keep None.
        """
        detail_path = path.join(
            self.device_path, JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME
        )
        if not path.isfile(detail_path):
            return routes
        with open(detail_path) as fp:
            communities = parse_show_route_protocol_bgp_evpn_communities(fp.read())
        return [
            attr.evolve(
                r, communities=communities.get((r.route_distinguisher, r.network))
            )
            if r.protocol == "BGP"
            else r
            for r in routes
        ]

    def _parse_evpn_ethernet_segment_routes(
        self,
    ) -> Sequence[JunosEvpnEthernetSegmentRoute]:
        show_route_path = path.join(
            self.device_path, JunosValidator.SHOW_ROUTE_FILENAME
        )
        if not path.isfile(show_route_path):
            return []
        with open(show_route_path) as fp:
            routes_text = fp.read()
        return parse_show_route_evpn_ethernet_segment_display_json(routes_text)

    def _parse_evpn_inclusive_multicast_routes(
        self,
    ) -> Sequence[JunosEvpnInclusiveMulticastRoute]:
        show_route_path = path.join(
            self.device_path, JunosValidator.SHOW_ROUTE_FILENAME
        )
        if not path.isfile(show_route_path):
            return []
        with open(show_route_path) as fp:
            routes_text = fp.read()
        return parse_show_route_evpn_inclusive_multicast_display_json(routes_text)

    @staticmethod
    def _compare_evpn_inclusive_multicast_routes(
        real_routes: Sequence[JunosEvpnInclusiveMulticastRoute],
        batfish_routes: Sequence[EvpnRibRoute],
    ) -> tuple[dict[Any, Any], list[EvpnRibRoute]]:
        """Each EVPN type 3 route on the device must be in Batfish.

        Batfish's evpnRib answer gives a type 3 route's originating router
        as its network (a /32) and has no Ethernet tag column, so a Batfish
        route matches a device route when it has the device route's route
        distinguisher and originator IP; two device routes that differ only
        in their Ethernet tag (one per VNI) match the same Batfish route.

        Returns the failures, keyed by ("type3", RD, network), and the Batfish routes
        that matched a device route.
        """
        real_keys: dict[tuple[str, str], JunosEvpnInclusiveMulticastRoute] = {}
        for real in real_routes:
            real_keys.setdefault(
                (real.route_distinguisher, f"{real.originator_ip}/32"), real
            )
        bf_keys = {(r.route_distinguisher, r.network) for r in batfish_routes}
        failures: dict[Any, Any] = {}
        for key, real in real_keys.items():
            if key not in bf_keys:
                failures[("type3", *key)] = (
                    f"Batfish is missing EVPN type 3 route {real.destination} "
                    f"(originated by {real.originator_ip}): {real}"
                )
        matched = [
            r for r in batfish_routes if (r.route_distinguisher, r.network) in real_keys
        ]
        return failures, matched

    @staticmethod
    def _compare_evpn_ethernet_segment_routes(
        real_routes: Sequence[JunosEvpnEthernetSegmentRoute],
        batfish_routes: Sequence[EvpnRibRoute],
    ) -> dict[Any, Any]:
        """Each EVPN type 1 or type 4 route on the device must be in Batfish.

        A Batfish route matches when it has the device route's route
        distinguisher and its network is the destination as Junos prints it.
        Batfish's evpnRib answer has no type 1 or type 4 routes, and
        EvpnRibRoute's network must be an IP prefix, so today every such
        device route is reported missing; the matching rule is to be revised
        when Batfish models these route types.
        """
        bf_keys = {(r.route_distinguisher, r.network) for r in batfish_routes}
        failures: dict[Any, Any] = {}
        for real in real_routes:
            key = (real.route_distinguisher, real.destination)
            if key not in bf_keys:
                failures[key] = (
                    f"Batfish is missing EVPN type {real.route_type} route "
                    f"for ESI {real.esi}: {real}"
                )
        return failures

    @staticmethod
    def _compare_evpn_routes(
        real_routes: Sequence[JunosEvpnRoute],
        batfish_routes: Sequence[EvpnRibRoute],
    ) -> dict[Any, Any]:
        failures: dict[Any, Any] = {}

        real_by_key: dict[tuple[str, str], JunosEvpnRoute] = {}
        for real_rt in real_routes:
            real_by_key[(real_rt.route_distinguisher, real_rt.network)] = real_rt

        bf_by_key: dict[tuple[str, str], EvpnRibRoute] = {}
        for bf_rt in batfish_routes:
            bf_by_key[(bf_rt.route_distinguisher, bf_rt.network)] = bf_rt

        for key in real_by_key.keys() - bf_by_key.keys():
            failures[key] = f"Batfish is missing EVPN route: {real_by_key[key]}"

        for key in bf_by_key.keys() - real_by_key.keys():
            failures[key] = f"Batfish has extra EVPN route: {bf_by_key[key]}"

        for key in real_by_key.keys() & bf_by_key.keys():
            real = real_by_key[key]
            bf = bf_by_key[key]
            diff: dict[str, str] = {}

            if real.as_path is not None and bf.as_path != tuple(real.as_path):
                diff["as_path"] = (
                    f"Batfish: {list(bf.as_path)}, real: {list(real.as_path)}"
                )

            if real.local_preference is not None:
                if bf.local_preference != real.local_preference:
                    diff["local_preference"] = (
                        f"Batfish: {bf.local_preference}, real: {real.local_preference}"
                    )

            valid_origin_pairs = {("I", "igp"), ("E", "egp"), ("?", "incomplete")}
            if (
                real.origin_type is not None
                and (real.origin_type, bf.origin_type) not in valid_origin_pairs
            ):
                diff["origin_type"] = (
                    f"Batfish: {bf.origin_type}, real: {real.origin_type}"
                )

            if real.communities is not None:
                real_communities = _canonicalize_evpn_communities(real.communities)
                bf_communities = _canonicalize_communities(bf.communities)
                if bf_communities != real_communities:
                    diff["communities"] = (
                        f"Batfish: {sorted(bf_communities)}, "
                        f"real: {sorted(real_communities)}"
                    )

            if diff:
                failures[key] = diff

        return failures

    def _parse_bgp_routes(self) -> Sequence[JunosBgpRoute]:
        # Prefer the detail-form file (includes BGP communities) when present;
        # fall back to the brief-form file for snapshots collected before the
        # collector was switched to "show route protocol bgp detail".
        for filename in (
            JunosValidator.SHOW_BGP_ROUTE_DETAIL_FILENAME,
            JunosValidator.SHOW_BGP_ROUTE_FILENAME,
        ):
            show_route_path = path.join(self.device_path, filename)
            if path.isfile(show_route_path):
                with open(show_route_path) as fp:
                    routes_text = fp.read()
                return parse_show_route_protocol_bgp_display_json(routes_text)
        return []

    def _parse_interface(self) -> Sequence[JunosInterface]:
        show_interface_path = path.join(
            self.device_path, JunosValidator.SHOW_INTERFACE_FILENAME
        )

        if not path.isfile(show_interface_path):
            return []

        with open(show_interface_path) as fp:
            interface_text = fp.read()
        return parse_show_interfaces_json(interface_text)

    def _compare_all_bgp_routes(
        self,
        real_routes: Sequence[JunosBgpRoute],
        batfish_routes: Sequence[BgpRibRoute],
    ) -> dict[Any, Any]:
        compare_communities = _snapshot_has_communities(real_routes)

        def cost_fn(real: JunosBgpRoute, bf: BgpRibRoute) -> CostResult:
            return _bgp_routes_cost(real, bf, compare_communities=compare_communities)

        matched_routes = match_pairs(real_routes, batfish_routes, cost_fn)
        # Don't report inactive device routes as missing from Batfish.
        # Inactive means BGP-best but lost to a lower-admin-distance protocol
        # in the main RIB — Batfish may or may not have them.
        return matched_pairs_to_failures(
            [
                (left, right, cost)
                for left, right, cost in matched_routes
                if right is not None or (left is not None and left.is_active)
            ]
        )


def _compare_vlans(
    name: str, batfish: InterfaceProperties, vlans: Sequence[JunosVlan]
) -> dict[str, str]:
    """Compares the VLANs that list a switch port with Batfish's.

    Batfish's VLANs that the device does not have are ignored: a trunk may
    allow them. The device's VLANs are those of the routing instances that
    list the port, or of every instance if none does.
    """
    members = [v for v in vlans if name in v.interfaces]
    instances = {v.instance for v in members}
    exist = {v.vlan_id for v in vlans if not instances or v.instance in instances}

    if batfish.switchport_mode == "TRUNK":
        bf_vlans = _expand_vlan_ranges(batfish.allowed_vlans)
    elif batfish.switchport_mode == "ACCESS" and batfish.access_vlan is not None:
        bf_vlans = {batfish.access_vlan}
    else:
        bf_vlans = set()

    device = {v.vlan_id for v in members}
    if bf_vlans & exist == device:
        return {}
    return {"vlans": f"Batfish: {sorted(bf_vlans & exist)}, JUNOS: {sorted(device)}"}


def _expand_vlan_ranges(ranges: str | None) -> set[int]:
    """The VLANs in Batfish's form of a set of them, e.g. "10,20-22"."""
    vlans: set[int] = set()
    for part in (ranges or "").split(","):
        if part:
            low, _, high = part.partition("-")
            vlans.update(range(int(low), int(high or low) + 1))
    return vlans


# Junos prints a few well-known communities symbolically; Batfish may emit
# them as their numeric form. Map both sides to a canonical string.
_WELL_KNOWN_COMMUNITY_MAP: dict[str, str] = {
    "no-export": "65535:65281",
    "no-advertise": "65535:65282",
    "no-export-subconfed": "65535:65283",
    "no-peer": "65535:65284",
}


# Junos's keyword for an extended community's subtype, as Batfish encodes it.
_EXTENDED_COMMUNITY_SUBTYPES: dict[str, int] = {"target": 0x02, "origin": 0x03}


def _canonicalize_route_target(s: str) -> str:
    """Convert a Junos ``target:GA:LA`` or ``origin:GA:LA`` to Batfish's form.

    Junos prints route targets and site-of-origin communities with the
    ``target`` or ``origin`` keyword; Batfish prints them as
    ``(type << 8 | subtype):GA:LA``, where subtype is 0x02 (route target) or
    0x03 (site of origin) and the type byte encodes the global
    administrator's form:

      * 2-byte-AS global admin (value <= 0xFFFF): type 0x00, printed as is
        (e.g. ``target:65000:36867`` -> ``2:65000:36867``, ``origin:65000:100``
        -> ``3:65000:100``).
      * IPv4-address global admin: type 0x01, printed as the address's
        32-bit integer with an ``L`` suffix (e.g. ``target:1.2.3.4:100`` ->
        ``258:16909060L:100``).
      * 4-byte-AS global admin (``L`` suffix, or a value > 0xFFFF): type
        0x02 (e.g. ``target:672277L:36867`` -> ``514:672277L:36867``). The
        token, with any ``L`` suffix, is kept as Junos printed it.
    """
    keyword, ga, la = s.split(":", 2)
    subtype = _EXTENDED_COMMUNITY_SUBTYPES[keyword]
    if "." in ga:
        octets = [int(o) for o in ga.split(".")]
        if len(octets) != 4 or any(o > 0xFF for o in octets):
            raise ValueError(
                f"Unrecognized global administrator in {s!r}; extend "
                "_canonicalize_route_target in JunosValidator.py"
            )
        address = int.from_bytes(bytes(octets), "big")
        return f"{0x0100 | subtype}:{address}L:{la}"
    four_byte = ga[-1:].lower() == "l" or int(ga) > 0xFFFF
    type_subtype = (0x0200 if four_byte else 0x0000) | subtype
    return f"{type_subtype}:{ga}:{la}"


def _canonicalize_community(s: str) -> str:
    """Return canonical form of a single community string.

    Accepts either the Junos symbolic name or the numeric form for the
    well-known communities listed in ``_WELL_KNOWN_COMMUNITY_MAP``. Junos
    route targets and site-of-origin communities (``target:GA:LA``,
    ``origin:GA:LA``) are rewritten to the numeric type-prefix form Batfish
    emits. Other forms (standard ``ASN:value``, ``large:..``) are returned
    verbatim because Junos and Batfish print them identically.
    """
    if s in _WELL_KNOWN_COMMUNITY_MAP:
        return _WELL_KNOWN_COMMUNITY_MAP[s]
    if s in _WELL_KNOWN_COMMUNITY_MAP.values():
        return s
    if s.startswith(("target:", "origin:")):
        return _canonicalize_route_target(s)
    # Loud-fail on unknown symbolic names so a future contributor adds the
    # mapping rather than silently ignoring the mismatch.
    if s and not s[0].isdigit() and ":" not in s:
        raise ValueError(
            f"Unrecognized symbolic community {s!r}; add it to "
            f"_WELL_KNOWN_COMMUNITY_MAP in junosValidator.py"
        )
    return s


def _canonicalize_communities(communities: Sequence[str]) -> frozenset[str]:
    return frozenset(_canonicalize_community(c) for c in communities)


# Canonical forms of a standard community and of a route target.
_STANDARD_COMMUNITY_OR_ROUTE_TARGET = re.compile(r"\d+:\d+|(2|258|514):\d+L?:\d+")


def _canonicalize_evpn_communities(communities: Sequence[str]) -> frozenset[str]:
    """Canonical form of the device's communities of an EVPN type 5 route.

    ``encapsulation:`` and ``router-mac:`` are left out. Anything else that is
    not a standard community or a route target raises ValueError.
    """
    canonical = _canonicalize_communities(
        [c for c in communities if not c.startswith(("encapsulation:", "router-mac:"))]
    )
    for community in canonical:
        if not _STANDARD_COMMUNITY_OR_ROUTE_TARGET.fullmatch(community):
            raise ValueError(
                f"Unsupported community {community!r} on an EVPN type 5 route; "
                "extend _canonicalize_evpn_communities in JunosValidator.py"
            )
    return canonical


def _snapshot_has_communities(real_routes: Sequence[JunosBgpRoute]) -> bool:
    """Return true iff any route in the snapshot carries communities.

    Snapshots collected with ``show route protocol bgp | display json`` (the
    pre-detail collector) never have communities. Treat such snapshots as
    not-comparable for communities so they keep validating cleanly.
    """
    return any(r.communities for r in real_routes)


def _bgp_routes_cost(
    real_route: JunosBgpRoute,
    batfish_route: BgpRibRoute,
    compare_communities: bool = True,
) -> CostResult:
    if real_route.network != batfish_route.network:
        return [("network", math.inf)]
    if real_route.vrf != batfish_route.vrf:
        return [("vrf", math.inf)]

    cost: CostResult = []
    real_metric = 0 if real_route.metric is None else real_route.metric

    # When Batfish shows ibgp and the device route is not known to be iBGP,
    # the route may have been learned via overlay iBGP in Batfish but underlay
    # eBGP on the device. AS path and origin_protocol will differ due to the
    # dual-plane architecture. A device route that is known to be iBGP (detail
    # form: peer AS == local AS) is compared like any other.
    protocol_mismatch = (
        batfish_route.protocol == "ibgp"
        and real_route.origin_protocol == "BGP"
        and real_route.is_ibgp is not True
    )

    if batfish_route.metric != real_metric:
        cost.append(("metric", 1.0))
    if batfish_route.local_preference != real_route.local_preference:
        cost.append(("local_preference", 1.0))
    if not protocol_mismatch and batfish_route.as_path != real_route.as_path:
        cost.append(("as_path", 1.0))
    assert batfish_route.origin_protocol is not None
    # Junos reports protocol BGP for both iBGP and eBGP routes.
    batfish_origin_protocol = batfish_route.origin_protocol.lower()
    if batfish_origin_protocol == "ibgp":
        batfish_origin_protocol = "bgp"
    if (
        not protocol_mismatch
        and batfish_origin_protocol != real_route.origin_protocol.lower()
    ):
        cost.append(("origin_protocol", 1.0))
    valid_origin_pairs = {("I", "igp"), ("E", "egp"), ("?", "incomplete")}
    if (real_route.origin_type, batfish_route.origin_type) not in valid_origin_pairs:
        cost.append(("origin_type", 1.0))
    if compare_communities and _canonicalize_communities(
        real_route.communities
    ) != _canonicalize_communities(batfish_route.communities):
        cost.append(("communities", 1.0))

    return cost


def _routes_cost(
    expected_route: JunosMainRibRoute, batfish_route: MainRibRoute
) -> CostResult:
    if expected_route.network != batfish_route.network:
        return [("network", math.inf)]
    if expected_route.vrf != batfish_route.vrf:
        return [("vrf", math.inf)]

    cost: CostResult = []

    cost += _compute_protocol_cost(expected_route, batfish_route)
    cost += _compute_nexthop_cost(expected_route, batfish_route.next_hop)

    if (expected_route.metric or 0) != batfish_route.metric:
        cost.append(("metric", 1.0))
    if expected_route.admin != batfish_route.admin:
        cost.append(("admin", 1.0))
    # A missing tag means no tag, except on BGP and EVPN routes: `show route`
    # omits their tags.
    tag_unknown = expected_route.tag is None and expected_route.protocol in (
        "BGP",
        "EVPN",
    )
    if not tag_unknown and (expected_route.tag or 0) != (batfish_route.tag or 0):
        cost.append(("tag", 1.0))

    return cost


def _compute_protocol_cost(
    expected_route: JunosMainRibRoute, batfish_route: MainRibRoute
) -> CostResult:
    _PROTOCOL_MAP = {
        "Direct": {"connected"},
        "Local": {"local"},
        "Aggregate": {"aggregate"},
        "Static": {"static"},
        "BGP": {"bgp", "ibgp"},
        "EVPN": {"bgp", "ibgp"},
        "OSPF": {"ospf", "ospfE1", "ospfE2", "ospfIA", "ospfIS"},
        # IPv4 routes learned over an OSPFv3 `realm ipv4-unicast` (RFC 5838).
        # Batfish has one OSPF route type for both versions.
        "OSPF3": {"ospf", "ospfE1", "ospfE2", "ospfIA", "ospfIS"},
        "IS-IS": {"isisL1", "isisL2", "isisEL1", "isisEL2"},
    }
    valid = _PROTOCOL_MAP.get(expected_route.protocol)
    if valid is not None and batfish_route.protocol in valid:
        return []
    return [("protocol", math.inf)]


def _is_mgmt_iface(junos_name: str | None) -> bool:
    """Return true iff Batfish treats this interface as a management interface."""
    if junos_name is None:
        return False
    return junos_name.startswith(("em0", "fxp0"))


def _compute_nexthop_cost(
    expected_route: JunosMainRibRoute, next_hop: NextHop
) -> CostResult:
    if _is_mgmt_iface(expected_route.next_hop_int) and isinstance(
        next_hop, NextHopDiscard
    ):
        return []

    if expected_route.nh_type in {"Discard", "Reject"} and isinstance(
        next_hop, NextHopDiscard
    ):
        return []
    if expected_route.nh_type in {"Discard", "Reject"} or isinstance(
        next_hop, NextHopDiscard
    ):
        return [("next_hop", 10.0)]

    if isinstance(next_hop, NextHopIp):
        if expected_route.protocol in ("Static", "BGP", "EVPN"):
            # Junos recursively resolves next-hops to underlay addresses while
            # Batfish reports the protocol-level next-hop.
            return []
        elif expected_route.next_hop_ip == next_hop.ip:
            return []
        else:
            return [("next_hop_ip", 1.0)]

    if isinstance(next_hop, NextHopInterface):
        cost: CostResult = []
        if expected_route.next_hop_int != next_hop.interface:
            cost.append(("next_hop_int", 5.0))
        if next_hop.ip is not None and expected_route.next_hop_ip != next_hop.ip:
            cost.append(("next_hop_ip", 1.0))
        return cost

    if isinstance(next_hop, NextHopVtep):
        # NextHopVtep carries the VTEP IP and VNI, but Junos resolves EVPN
        # routes to underlay physical next-hops.
        return []

    raise ValueError("Unsupported next hop " + repr(next_hop))


def _is_local_discard_host_route(route: MainRibRoute) -> bool:
    """Check if a Batfish route is a local /32 discard route.

    Batfish creates these for deactivated interfaces.
    """
    return (
        isinstance(route.next_hop, NextHopDiscard)
        and route.protocol == "local"
        and route.network.endswith("/32")
    )


def _merge_underlay_ecmp(
    real_routes: Sequence[JunosMainRibRoute], batfish_routes: Sequence[MainRibRoute]
) -> list[JunosMainRibRoute]:
    """Drops the extra underlay next hops of the device's EVPN routes.

    Junos lists one next hop per underlay path to a VTEP, while Batfish has one
    route per VTEP. Where Batfish has n VTEP routes for a prefix, at most n of
    the device's otherwise identical entries are kept.
    """
    vteps = Counter(
        (r.vrf, r.network)
        for r in batfish_routes
        if isinstance(r.next_hop, NextHopVtep)
    )
    kept: Counter[JunosMainRibRoute] = Counter()
    merged = []
    for route in real_routes:
        limit = vteps[(route.vrf, route.network)]
        if route.protocol == "EVPN" and limit:
            key = attr.evolve(route, next_hop_ip=None, next_hop_int=None)
            if kept[key] == limit:
                continue
            kept[key] += 1
        merged.append(route)
    return merged


def filter_route(real_route: JunosMainRibRoute) -> bool:
    # Multipath routes are ECMP resolution entries, not independent routes
    if real_route.protocol == "Multipath":
        return True
    # Juniper throws in a multicast route when you're using OSPF, filter it out
    if real_route.network.startswith("224.0.0") and real_route.nh_type == "MultiRecv":
        return True
    # mgmt_junos is the management routing instance (vrnetlab/vMX)
    elif real_route.vrf == "mgmt_junos":
        return True
    elif _is_mgmt_iface(real_route.next_hop_int):
        return True
    # batfish creates only active routes
    elif not real_route.active:
        return True
    else:
        return False
