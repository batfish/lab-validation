import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import AbstractSet, Any

import attr
from pybatfish.datamodel import (
    NextHop,
    NextHopDiscard,
    NextHopInterface,
    NextHopIp,
    NextHopVrf,
)

from lab_validation.parsers.ios.commands.access_lists import (
    parse_show_ip_access_lists,
)
from lab_validation.parsers.ios.commands.bgp_neighbors import (
    parse_show_ip_bgp_all_neighbor,
)
from lab_validation.parsers.ios.commands.crypto_session import (
    parse_show_crypto_session_detail,
)
from lab_validation.parsers.ios.commands.eigrp import (
    parse_show_ip_eigrp_neighbors,
)
from lab_validation.parsers.ios.commands.interfaces import parse_show_interfaces
from lab_validation.parsers.ios.commands.local_policy import (
    parse_show_ip_local_policy,
)
from lab_validation.parsers.ios.commands.ospf import (
    parse_show_ip_ospf_neighbor,
)
from lab_validation.parsers.ios.commands.route import parse_show_ip_route
from lab_validation.parsers.ios.commands.show_bgp_all import parse_show_bgp_all
from lab_validation.parsers.ios.commands.show_bgp_detail import parse_show_bgp_detail
from lab_validation.parsers.ios.commands.vrf import parse_show_vrf
from lab_validation.parsers.ios.models.bgp import IosBgpPathDetail, IosBgpRoute
from lab_validation.parsers.ios.models.routes import IosIpRoute
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.batfish_models.runtime_data import NodeRuntimeData
from lab_validation.validators.batfish_models.undefined_references import (
    UndefinedReference,
)
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.utils.admin_states import compare_admin_state

from .utils.bgp_sessions import compare_bgp_sessions
from .utils.igp_adjacencies import (
    MANAGEMENT_VRFS,
    DeviceIgpNeighbor,
    compare_igp_adjacencies,
)
from .utils.ipsec_sessions import DeviceIpsecTunnel, compare_ipsec_sessions
from .utils.validation_utils import CostResult, match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# Batfish's structure types (CiscoStructureType) a reference to an IPv4 access
# list can name. "show ip access-lists" lists every IPv4 access list the
# device has, so a reference of one of these types to a name it lists is
# defined on the device.
_IPV4_ACL_STRUCTURE_TYPES = frozenset(
    {
        "acl",
        "ipv4/6 acl",
        "ipv4 acl",
        "extended ipv4 access-list",
        "standard ipv4 access-list",
    }
)


# The IPsec SA of a session in UP-NO-IKE has outlived its IKE SA. UP-IDLE has
# an IKE SA and no IPsec SA.
_UP_CRYPTO_SESSION_STATUSES = frozenset({"UP-ACTIVE", "UP-NO-IKE"})


# "show ip eigrp vrf NAME [neighbors]", as a lab's file is named.
_EIGRP_VRF_FILE = re.compile(r"show_ip_eigrp_vrf_(.+?)(?:_neighbors)?\.txt")

# IOS's names for well-known communities.
_WELL_KNOWN_COMMUNITIES = {
    "internet": "0:0",
    "gshut": "65535:0",
    "no-export": "65535:65281",
    "no-advertise": "65535:65282",
    "local-AS": "65535:65283",
}

_ORIGIN_CODES = {"igp": "i", "egp": "e", "incomplete": "?"}

# A standard community in Batfish's Communities column, which also has
# extended ones, such as "2:65003:11".
_STANDARD_COMMUNITY = re.compile(r"\d+:\d+")


def _canonicalize_community(community: str) -> str:
    """Returns "AA:NN" for a standard community as IOS prints it.

    IOS prints one decimal number without "ip bgp-community new-format".
    """
    if community in _WELL_KNOWN_COMMUNITIES:
        return _WELL_KNOWN_COMMUNITIES[community]
    if community.isdigit():
        high, low = divmod(int(community), 1 << 16)
        return f"{high}:{low}"
    if _STANDARD_COMMUNITY.fullmatch(community):
        return community
    raise ValueError(f"Unrecognized community {community!r}")


def _parse_as_path(text: str) -> tuple[int | tuple[int, ...], ...]:
    """Reads an AS path as IOS prints it, such as "64512 {65003,65004}".

    An AS_SET is printed in braces. One of a single AS is that AS, as in
    Batfish's AS_Path column, which prints it with no braces; a larger one is
    a tuple of its ASes, as convert_as_path reads Batfish's "{65003,65004}".
    """
    ret: list[int | tuple[int, ...]] = []
    for part in text.split():
        if part.startswith("{"):
            assert part.endswith("}"), text
            members = tuple(int(a) for a in part[1:-1].split(","))
            ret.append(members[0] if len(members) == 1 else members)
        else:
            ret.append(int(part))
    return tuple(ret)


def _route_from_detail(path: IosBgpPathDetail) -> IosBgpRoute:
    # IOS prints the importing VRF's router ID for a path imported from another
    # VRF "from 0.0.0.0", and Batfish keeps the source VRF's originator.
    originator_id = None
    if not (path.imported and path.peer == "0.0.0.0"):
        originator_id = path.originator or path.router_id
    assert path.local_preference is not None, path
    return IosBgpRoute(
        # A VPNv4 prefix is "<route distinguisher>:<prefix>".
        network=path.prefix.rsplit(":", 1)[-1],
        next_hop_ip=path.next_hop,
        best_path=True,
        metric=path.metric or 0,
        local_preference=path.local_preference,
        weight=path.weight or 0,
        as_path=_parse_as_path(path.as_path),
        origin_type=_ORIGIN_CODES[path.origin],
        communities=frozenset(map(_canonicalize_community, path.communities)),
        originator_id=originator_id,
    )


class IosValidator(VendorValidator):
    def __init__(self, device_path: Path) -> None:
        self.device_path: Path = device_path

    def get_runtime_data(self) -> NodeRuntimeData:
        """Currently produces empty NodeRuntimeData. Pending show interfaces"""
        return NodeRuntimeData()

    def validate_undefined_references(
        self, references: Sequence[UndefinedReference]
    ) -> dict[Any, Any] | None:
        """Fails each IPv4 access-list reference Batfish reports undefined
        that "show ip access-lists" lists, such as one the software defines
        without a line in the running configuration."""
        path = self.device_path / "show_ip_access-lists.txt"
        if not path.exists():
            return None
        device_acls = parse_show_ip_access_lists(path.read_text())
        failures: dict[Any, Any] = {}
        for ref in references:
            if ref.struct_type in _IPV4_ACL_STRUCTURE_TYPES and (
                ref.ref_name in device_acls
            ):
                failures.setdefault(ref.ref_name, []).append(
                    f"Batfish: undefined {ref.struct_type} ({ref.context}), "
                    "IOS: listed by show ip access-lists"
                )
        return failures

    def validate_unused_structures(
        self, structures: Sequence[UnusedStructure]
    ) -> dict[Any, Any] | None:
        """Fails each route-map Batfish reports unused that "show ip local
        policy" says local policy routing uses."""
        path = self.device_path / "show_ip_local_policy.txt"
        if not path.exists():
            return None
        local_policy = parse_show_ip_local_policy(path.read_text())
        failures: dict[Any, Any] = {}
        for struct in structures:
            if struct.struct_type == "route-map" and struct.struct_name == local_policy:
                failures.setdefault(struct.struct_name, []).append(
                    "Batfish: unused route-map, "
                    "IOS: show ip local policy uses it for local policy routing"
                )
        return failures

    def validate_bgp_sessions(
        self, sessions: Sequence[BgpSessionState]
    ) -> dict[Any, Any] | None:
        path = self.device_path / "show_ip_bgp_all_neighbor.txt"
        if not path.exists():
            return None
        device = [
            BgpSessionState(
                vrf=n.vrf,
                remote_ip=n.neighbor,
                established=n.state == "Established",
            )
            for n in parse_show_ip_bgp_all_neighbor(path.read_text())
        ]
        return compare_bgp_sessions(device, sessions)

    def validate_ipsec_sessions(
        self, sessions: Sequence[IpsecSession]
    ) -> dict[Any, Any] | None:
        """Compares the sessions of tunnel interfaces. A tunnel is up if any of
        its sessions is."""
        path = self.device_path / "show_crypto_session_detail.txt"
        if not path.exists():
            return None
        statuses: dict[str, list[str]] = {}
        for session in parse_show_crypto_session_detail(path.read_text()):
            # Crypto maps are listed under their physical interface, and some
            # sessions that are down under "(unknown)".
            if session.interface.startswith("Tunnel"):
                statuses.setdefault(session.interface, []).append(session.status)
        device = [
            DeviceIpsecTunnel(
                interface=name,
                up=not _UP_CRYPTO_SESSION_STATUSES.isdisjoint(found),
                state=", ".join(sorted(set(found))),
            )
            for name, found in statuses.items()
        ]
        return compare_ipsec_sessions(device, sessions)

    def validate_igp_adjacencies(
        self, adjacencies: Sequence[IgpAdjacency]
    ) -> dict[Any, Any] | None:
        """Compares OSPF neighbors that are Full, and EIGRP neighbors that
        are listed, with Batfish's edges.

        EIGRP is compared in the VRFs whose neighbors were collected.
        """
        ospf = self._get_ospf_neighbors()
        eigrp, eigrp_vrfs = self._get_eigrp_neighbors()
        if ospf is None and not eigrp_vrfs:
            return None
        batfish = [
            a
            for a in adjacencies
            if (a.protocol == "OSPF" and ospf is not None)
            or (a.protocol == "EIGRP" and a.vrf in eigrp_vrfs)
        ]
        return compare_igp_adjacencies((ospf or []) + eigrp, batfish)

    def _get_ospf_neighbors(self) -> list[DeviceIgpNeighbor] | None:
        path = self.device_path / "show_ip_ospf_neighbor.txt"
        if not path.exists():
            return None
        # "show ip ospf neighbor" does not say which VRF an interface is in.
        management: set[str] = set()
        vrfs_path = self.device_path / "show_vrf.txt"
        if vrfs_path.exists():
            management = {
                iface.lower()
                for v in parse_show_vrf(vrfs_path.read_text())
                if v.name in MANAGEMENT_VRFS
                for iface in v.interfaces
            }
        return [
            DeviceIgpNeighbor(
                protocol="OSPF",
                interface=n.interface,
                address=n.address,
                state=f"{n.state}/{n.role}",
                # Two DROTHERs on a segment stay in 2WAY, and Batfish has an
                # edge between them.
                adjacent=(
                    None
                    if (n.state, n.role) == ("2WAY", "DROTHER")
                    else n.state == "FULL"
                ),
            )
            for n in parse_show_ip_ospf_neighbor(path.read_text())
            if n.interface.lower() not in management
        ]

    def _get_eigrp_neighbors(self) -> tuple[list[DeviceIgpNeighbor], set[str]]:
        """Returns the EIGRP neighbors, and the VRFs they were collected in."""
        files: dict[str, Path] = {}
        default_path = self.device_path / "show_ip_eigrp_neighbors.txt"
        if default_path.exists():
            files["default"] = default_path
        for path in sorted(self.device_path.glob("show_ip_eigrp_vrf_*.txt")):
            m = _EIGRP_VRF_FILE.fullmatch(path.name)
            assert m is not None, path
            files[m[1]] = path
        neighbors = [
            DeviceIgpNeighbor(
                protocol="EIGRP",
                interface=n.interface,
                address=n.address,
                state="listed",
                adjacent=True,
            )
            for path in files.values()
            for n in parse_show_ip_eigrp_neighbors(path.read_text())
            if n.vrf not in MANAGEMENT_VRFS
        ]
        return neighbors, set(files)

    def validate_bgp_rib_routes(self, routes: Sequence[BgpRibRoute]) -> dict[Any, Any]:
        """Validating BGP RIB routes from all VRFs"""
        return IosValidator._compare_all_bgp_rib_routes(
            self._get_bgp_rib_all_vrfs(), routes
        )

    @staticmethod
    def _compare_all_bgp_rib_routes(
        expected_routes: Sequence[tuple[str, IosBgpRoute]],
        bf_routes: Sequence[BgpRibRoute],
    ) -> dict[Any, Any]:
        matched_routes = match_pairs(
            expected_routes,
            bf_routes,
            IosValidator._diff_bgp_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        if_file = self.device_path / "show_interfaces.txt"
        ios_interfaces = parse_show_interfaces(if_file.read_text())

        diffs: dict[Any, Any] = {}
        batfish_index = {i.name: i for i in batfish_interfaces}
        real_ifnames = ios_interfaces.keys()
        for name in batfish_index.keys() - real_ifnames:
            diffs[name] = f"Extra interface in Batfish: {batfish_index[name]}"
        for name, ios_if in ios_interfaces.items():
            batfish_if = batfish_index.get(name)
            if batfish_if is None:
                diffs[name] = f"Missing interface in Batfish: {ios_interfaces[name]}"
                continue
            if batfish_if.vrf == "management":
                continue
            diff = IosValidator._compare_interfaces(ios_if, batfish_if)
            if diff:
                diffs[name] = diff
        return diffs

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        """Validating main RIB routes from all VRFs"""
        real_routes: Sequence[IosIpRoute] = self._get_main_rib_all_vrfs()
        # excluding "management routes"
        real_routes = [route for route in real_routes if route.vrf != "management"]
        matched_routes = match_pairs(
            real_routes,
            batfish_routes,
            IosValidator._diff_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    @staticmethod
    def _compare_interfaces(
        ios_interface: dict[str, Any], batfish_if: InterfaceProperties
    ) -> dict[str, str]:
        diff = {}

        ios_active = ios_interface["enabled"]
        if batfish_if.active != ios_interface["enabled"]:
            diff["active"] = f"Batfish: {batfish_if.active}, IOS: {ios_active}"

        diff.update(compare_admin_state(ios_interface["admin_up"], batfish_if))

        ios_bw = ios_interface["bandwidth"] * 1000
        if batfish_if.bandwidth != ios_bw:
            diff["bandwidth"] = f"Batfish: {batfish_if.bandwidth}, IOS: {ios_bw}"

        ios_speed = ios_interface.get("port_speed", None)
        if batfish_if.speed != ios_speed:
            if ios_speed is not None:
                # IOS may not include speed data
                diff["speed"] = f"Batfish: {batfish_if.speed}, IOS: {ios_speed}"

        ios_prefixes = list(ios_interface.get("ipv4", {}).keys())
        if batfish_if.all_prefixes != ios_prefixes:
            diff["ipv4 address"] = (
                f"Batfish: {batfish_if.all_prefixes}, IOS: {ios_prefixes}"
            )

        return diff

    @staticmethod
    def _diff_bgp_routes_cost(
        ios_route_and_vrf: tuple[str, IosBgpRoute], bf_route: BgpRibRoute
    ) -> CostResult:
        expected_vrf = ios_route_and_vrf[0]
        if expected_vrf != bf_route.vrf:
            return [("vrf", math.inf)]
        ios_route = ios_route_and_vrf[1]
        if ios_route.network != bf_route.network:
            return [("network", math.inf)]

        cost: CostResult = []

        if bf_route.metric != ios_route.metric:
            cost.append(("metric", 1.0))

        if bf_route.local_preference != ios_route.local_preference:
            cost.append(("local_preference", 1.0))

        if bf_route.weight != ios_route.weight:
            cost.append(("weight", 1.0))

        if bf_route.as_path != ios_route.as_path:
            # TODO Better AS path comparison
            cost.append(("as_path", 1.0))

        if not IosValidator._bgp_origin_type_compatible(
            bf_route.origin_type, ios_route.origin_type
        ):
            cost.append(("origin_type", 1.0))

        if ios_route.communities is not None and ios_route.communities != {
            c for c in bf_route.communities if _STANDARD_COMMUNITY.fullmatch(c)
        }:
            cost.append(("communities", 1.0))

        if (
            ios_route.originator_id is not None
            and bf_route.originator_id != ios_route.originator_id
        ):
            cost.append(("originator_id", 1.0))

        cost += IosValidator.compute_bgp_nexthop_cost(ios_route, bf_route.next_hop)

        return cost

    @staticmethod
    def is_local_route(r: IosBgpRoute) -> bool:
        return r.weight == 32768 and r.next_hop_ip == "0.0.0.0"

    @staticmethod
    def compute_bgp_nexthop_cost(
        ios_route: IosBgpRoute, next_hop: NextHop
    ) -> CostResult:
        if isinstance(next_hop, NextHopDiscard):
            if IosValidator.is_local_route(ios_route):
                return []
            return [("next_hop", 10.0)]

        if isinstance(next_hop, NextHopIp):
            if ios_route.next_hop_ip == next_hop.ip:
                return []
            return [("next_hop_ip", 1.0)]

        if isinstance(next_hop, NextHopVrf):
            # It's indistinguishable in IOS show data, trust Batfish.
            # TODO: We simply need to not build labs where the same route is originated in different VRFs.
            return []

        raise ValueError("Unsupported next hop " + repr(next_hop))

    @staticmethod
    def _bgp_origin_type_compatible(bf: str, ios: str) -> bool:
        if bf == "igp":
            return bool(ios == "i")
        elif bf == "egp":
            return bool(ios == "e")
        assert bf == "incomplete"
        return bool(ios == "?")

    def _get_main_rib_all_vrfs(self) -> Sequence[IosIpRoute]:
        """Parses and returns the main rib for all VRFs."""

        default_vrf_routes_path = self.device_path / "show_ip_route.txt"
        assert default_vrf_routes_path.is_file()

        all_files = [default_vrf_routes_path]

        # Interface (as named in routes) -> the VRF it belongs to
        iface_vrfs: dict[str, str] = {}
        vrfs_path = self.device_path / "show_vrf.txt"
        if vrfs_path.is_file():
            vrfs = parse_show_vrf(vrfs_path.read_text())
            for v in vrfs:
                for iface in v.interfaces:
                    iface_vrfs[iface.lower()] = v.name
            all_files.extend(
                self.device_path / f"show_ip_route_vrf_{v.name}.txt" for v in vrfs
            )

        all_vrf_ip_routes: list[IosIpRoute] = []
        for vrf_routes_file in all_files:
            vrf_routes_text = vrf_routes_file.read_text()
            ios_vrf_routes: Sequence[IosIpRoute] = parse_show_ip_route(vrf_routes_text)
            all_vrf_ip_routes += [
                IosValidator._with_leaked_source_vrf(r, iface_vrfs)
                for r in ios_vrf_routes
            ]
        return all_vrf_ip_routes

    @staticmethod
    def _with_leaked_source_vrf(
        route: IosIpRoute, iface_vrfs: dict[str, str]
    ) -> IosIpRoute:
        """Fills in the source VRF of a leaked route that has an outgoing interface.

        IOS prints "(vrf)" after a next-hop IP, but not for a leaked route whose next
        hop is a directly connected interface. In that case, the source VRF is the one
        that the interface belongs to.
        """
        if route.source_vrf is not None or route.next_hop_int is None:
            return route
        iface_vrf = iface_vrfs.get(route.next_hop_int.lower())
        if iface_vrf is None or iface_vrf == route.vrf:
            return route
        return attr.evolve(route, source_vrf=iface_vrf)

    def _get_default_local_preference(self) -> int:
        """Returns the BGP default local preference in the node's running config."""
        snapshot = self.device_path.parent.parent
        config = snapshot / "configs" / self.device_path.name
        path = config / "show_running-config.txt"
        if path.is_file():
            match = re.search(
                r"^ bgp default local-preference (\d+)$", path.read_text(), re.MULTILINE
            )
            if match:
                return int(match.group(1))
        return 100

    def _get_bgp_rib_all_vrfs(self) -> Sequence[tuple[str, IosBgpRoute]]:
        """Parses and returns the best and multipath BGP routes of all VRFs.

        Reads "show ip bgp all detail" if it was collected, and otherwise the
        table of "show ip bgp all".
        """
        detail_path = self.device_path / "show_ip_bgp_all_detail.txt"
        if detail_path.is_file():
            return self._get_bgp_rib_from_detail(detail_path.read_text())

        bgp_path = self.device_path / "show_ip_bgp_all.txt"
        assert bgp_path.is_file()

        text = bgp_path.read_text()
        bgp_afs = parse_show_bgp_all(text, self._get_default_local_preference())
        ret: list[tuple[str, IosBgpRoute]] = []
        for af in bgp_afs:
            if af.name not in ["IPv4 Unicast", "VPNv4 Unicast"]:
                continue
            for v in af.vrfs:
                for r in v.routes:
                    if r.best_path:
                        ret.append((v.name, r))
        return ret

    @staticmethod
    def _get_bgp_rib_from_detail(text: str) -> list[tuple[str, IosBgpRoute]]:
        # Fail on other output, such as a rejected command, rather than read
        # it as a RIB with no routes.
        if text.strip() == "% BGP not active":
            return []
        assert "For address family:" in text, text[:200]
        return [
            (path.vrf, _route_from_detail(path))
            for path in parse_show_bgp_detail(text)
            if path.best or path.multipath
        ]

    @staticmethod
    def _diff_routes_cost(
        expected_route: IosIpRoute, batfish_route: MainRibRoute
    ) -> CostResult:
        if expected_route.network != batfish_route.network:
            return [("network", math.inf)]
        if expected_route.vrf != batfish_route.vrf:
            return [("vrf", math.inf)]

        cost: CostResult = []

        cost += IosValidator.compute_protocol_cost(
            expected_route.protocol, batfish_route.protocol
        )
        if expected_route.metric != batfish_route.metric:
            if expected_route.protocol == "ospfIS":
                # IOS doesn't put metric in the show output for these routes.
                pass
            else:
                cost.append(("metric", 1.0))
        if expected_route.admin != batfish_route.admin:
            if expected_route.protocol == "ospfIS":
                # IOS doesn't put AD in the show output for these routes.
                pass
            else:
                cost.append(("admin", 1.0))

        cost += IosValidator._next_hop_cost(expected_route, batfish_route.next_hop)

        return cost

    @staticmethod
    def _next_hop_cost(ios_route: IosIpRoute, next_hop: NextHop) -> CostResult:
        if isinstance(next_hop, NextHopDiscard):
            if ios_route.next_hop_int == "Null0":
                return []
            return [("next_hop", 10.0)]
        elif ios_route.next_hop_int == "Null0":
            return [("next_hop", 10.0)]

        if isinstance(next_hop, NextHopInterface):
            cost: CostResult = []
            if (
                ios_route.next_hop_int is None
                or ios_route.next_hop_int.lower() != next_hop.interface.lower()
            ):
                cost.append(("next_hop_int", 1.0))
            if next_hop.ip is not None and next_hop.ip != ios_route.next_hop_ip:
                cost.append(("next_hop_ip", 1.0))
            return cost

        if isinstance(next_hop, NextHopIp):
            if next_hop.ip != ios_route.next_hop_ip:
                return [("next_hop_ip", 1.0)]
            return []

        if isinstance(next_hop, NextHopVrf):
            if next_hop.vrf != ios_route.source_vrf:
                return [("next_hop_vrf", 5.0)]
            return []

        raise ValueError("Unsupported next hop " + repr(next_hop))

    @staticmethod
    def compute_protocol_cost(ios_protocol: str, batfish_protocol: str) -> CostResult:
        if ios_protocol == batfish_protocol:
            return []

        # IOS does not provide granular(IBGP/EBGP) info. IOS will only show `bgp`, while Batfish will say IBGP.
        # IOS also shows a BGP aggregate (`aggregate-address`) as `B`, while Batfish
        # labels it `aggregate`.
        if ios_protocol == "bgp" and batfish_protocol in {"ibgp", "bgp", "aggregate"}:
            return []

        # Both IOS and Batfish model OSPF subtype. So if they disagree, return 1.
        ospf_sub_types = {"ospf", "ospfE1", "ospfE2", "ospfIA"}
        if ios_protocol in ospf_sub_types and batfish_protocol in ospf_sub_types:
            return [("protocol", 1.0)]

        # Both IOS and Batfish model EIGRP subtype. So if they disagree, return 1.
        eigrp_sub_types = {"eigrp", "eigrpEX"}
        if ios_protocol in eigrp_sub_types and batfish_protocol in eigrp_sub_types:
            return [("protocol", 1.0)]

        # IOS prints the IS-IS level of a route (L1, L2), and Batfish labels
        # IS-IS routes by level too. If they disagree, return 1.
        isis_sub_types = {
            "isis",
            "isisL1",
            "isisL2",
            "isisEL1",
            "isisEL2",
        }
        if ios_protocol in isis_sub_types and batfish_protocol in isis_sub_types:
            return [("protocol", 1.0)]

        # Protocols are completely different. (TODO: update when we have labs with other protocols that have subtypes)
        return [("protocol", math.inf)]
