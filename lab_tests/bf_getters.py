import re
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

import pandas as pd
import requests
from pybatfish.client.session import Session
from pybatfish.datamodel.answer import TableAnswer
from pybatfish.exception import BatfishException

from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.undefined_references import (
    UndefinedReference,
)
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.batfish_models.vxlan import EvpnL3Vni, VxlanVniProperties
from lab_validation.validators.vendor_validator import ValidationError

_VLAN_IFACE_PREFIXES = ("irb.", "vlan")

# In the errors of a question that needs a data plane that crashed: the first
# such question gets the former, and each later one the latter.
_DATAPLANE_FAILURES = ("REQUEUEFAILURE", "DATAPLANING_FAIL")

# pybatfish puts only the end of a long work log in its error.
_FULL_LOG = re.compile(r"^Full log written to (.+)$", re.MULTILINE)

# What Batfish's work log has before the stack trace of the exception.
_LOG_EXCEPTION = re.compile(
    r"Exception in container:[^,\n]*, testrig:[^;\n]*; exception:"
)

_STACK_LINE = re.compile(r"\t+(at |\.\.\. \d+ more|Suppressed: )")

# The text on each snapshot's data plane failure, by session.
_dataplane_errors: WeakKeyDictionary[Session, dict[str, str]] = WeakKeyDictionary()


class BatfishAnswerError(ValidationError):
    """Batfish could not answer a question about the snapshot.

    Raised when Batfish fails while computing what a question needs, most
    often the data plane. That is a modeling failure on the lab's configs, so
    it is a ValidationError: a sickbay entry can mark the tests it breaks as
    expected failures, and they turn into strict XPASS when Batfish is fixed.
    """


def answer_or_validation_error(question: Any, snapshot: str, bf: Session) -> Any:
    """Answers ``question`` on ``snapshot``, raising BatfishAnswerError if Batfish fails."""
    name = getattr(question, "get_name", lambda: type(question).__name__)()
    with batfish_answer_errors(name, snapshot, bf):
        return question.answer(snapshot=snapshot)


@contextmanager
def batfish_answer_errors(name: str, snapshot: str, bf: Session) -> Iterator[None]:
    """Raises BatfishAnswerError if Batfish fails to answer within the context.

    If the data plane crashed, the error has the exception Batfish threw.
    """
    try:
        yield
    except (BatfishException, requests.exceptions.HTTPError) as e:
        message = f"Batfish failed to answer {name} on snapshot {snapshot}: {e}"
        if any(failure in str(e) for failure in _DATAPLANE_FAILURES):
            errors = _dataplane_errors.setdefault(bf, {})
            if snapshot not in errors:
                errors[snapshot] = _find_dataplane_error(bf, snapshot)
            message = f"{message}\n{errors[snapshot]}"
        raise BatfishAnswerError(message) from e


def _find_dataplane_error(bf: Session, snapshot: str) -> str:
    """Computes the crashed data plane again, and describes how that went.

    The errors of the questions do not say why it crashed.
    """
    rerun = "Computing the data plane again to find the exception"
    try:
        bf.generate_dataplane(snapshot)
    except (BatfishException, requests.exceptions.RequestException) as e:
        exception = _exception_in_log(str(e))
        if exception is not None:
            return f"The data plane failed with: {exception}"
        first_line = str(e).partition("\n")[0]
        return f"{rerun} failed without one in its log: {first_line}"
    return f"{rerun} succeeded."


def _exception_in_log(error: str) -> str | None:
    """The exception in the work log of a pybatfish error, if it has one.

    Returns the class and message of the exception and of each of its causes,
    without the stack frames.
    """
    full_log = _FULL_LOG.search(error)
    log = error if full_log is None else Path(full_log[1]).read_text()
    match = _LOG_EXCEPTION.search(log)
    if match is None:
        return None
    # The JSON answer follows the stack trace.
    trace = log[match.end() :].split('{"answerElements"', 1)[0]
    kept = []
    in_message = True
    # A message can have several lines.
    for line in trace.rstrip("\n").split("\n"):
        if _STACK_LINE.match(line):
            in_message = False
        elif line.startswith("Caused by: "):
            in_message = True
        if in_message:
            kept.append(line)
    return "\n".join(kept)


def get_vni_backed_ifaces(
    interface_properties: TableAnswer, l2_vni_properties: pd.DataFrame
) -> dict[str, set[str]]:
    """Compute the set of VLAN/IRB interface names with VNI backing per node.

    Combines L2 VNIs (from vxlanVniProperties, which provides VLAN numbers
    directly) and L3 VNIs (detected by nve~ interfaces sharing a VRF with a
    VLAN/IRB interface in interfaceProperties).
    """
    # Build L2 VNI VLAN numbers per node
    l2_vlans: dict[str, set[int]] = defaultdict(set)
    for _, row in l2_vni_properties.iterrows():
        l2_vlans[row["Node"]].add(int(row["VLAN"]))

    # Scan interfaceProperties for nve~ VRFs and VLAN/IRB interfaces
    nve_vrfs: dict[str, set[str]] = defaultdict(set)
    ifaces_by_vrf: dict[str, dict[str, list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in interface_properties.rows:
        hostname = r["Interface"]["hostname"]
        iface = r["Interface"]["interface"]
        vrf = r["VRF"]
        if iface.startswith("nve~"):
            nve_vrfs[hostname].add(vrf)
        if iface.lower().startswith(_VLAN_IFACE_PREFIXES):
            ifaces_by_vrf[hostname][vrf].append(iface)

    # Collect VNI-backed interface names
    result: dict[str, set[str]] = defaultdict(set)

    # L2 VNIs: match VLAN number from vxlanVniProperties to interface names.
    # Interface naming: irb.{vlan} (Junos) or Vlan{vlan} (NX-OS/EOS).
    for hostname, vlans in l2_vlans.items():
        for vrf_ifaces in ifaces_by_vrf[hostname].values():
            for iface in vrf_ifaces:
                for vlan in vlans:
                    if iface == f"irb.{vlan}" or iface.lower() == f"vlan{vlan}":
                        result[hostname].add(iface)

    # L3 VNIs: any VLAN/IRB in a VRF that also has an nve~ interface
    for hostname, vrfs in nve_vrfs.items():
        for vrf in vrfs:
            for iface in ifaces_by_vrf[hostname].get(vrf, []):
                result[hostname].add(iface)

    return dict(result)


def get_batfish_interfaces(
    interface_properties: TableAnswer, node: str
) -> list[InterfaceProperties]:
    """Extract all interface properties for the given node and convert them into InterfaceProperties."""
    return list(
        InterfaceProperties(
            name=r["Interface"]["interface"],
            access_vlan=r["Access_VLAN"],
            active=r["Active"],
            admin_up=r["Admin_Up"],
            all_prefixes=r.get("All_Prefixes", []),
            allowed_vlans=r["Allowed_VLANs"],
            bandwidth=r["Bandwidth"],
            description=r["Description"],
            encapsulation_vlan=r["Encapsulation_VLAN"],
            interface_type=r.get("Interface_Type"),
            native_vlan=r["Native_VLAN"],
            mtu=r["MTU"],
            speed=r["Speed"],
            switchport=r["Switchport"],
            switchport_mode=r["Switchport_Mode"],
            vrf=r["VRF"],
            spanning_tree_portfast=r.get("Spanning_Tree_Portfast"),
        )
        for r in interface_properties.rows
        if (
            node == r["Interface"]["hostname"]
            # Skip generated tenant VRF L3 VNI interfaces
            and not r["Interface"]["interface"].startswith("nve~")
        )
    )


def get_batfish_main_rib_routes(
    routes_answer: pd.DataFrame, node: str
) -> list[MainRibRoute]:
    """Extract main rib routes for the given node and convert them into MainRibRoutes."""
    node_routes = routes_answer[routes_answer.Node == node]
    return node_routes.apply(
        lambda r: MainRibRoute(
            network=r["Network"],
            vrf=r["VRF"],
            next_hop=r["Next_Hop"],
            protocol=r["Protocol"],
            metric=r["Metric"],
            admin=r["Admin_Distance"],
            tag=r["Tag"],
        ),
        axis=1,
    ).values.tolist()


def get_batfish_bgp_routes(routes_answer: pd.DataFrame, node: str) -> list[BgpRibRoute]:
    """Extract BGP routes for the given node and convert them into BgpRibRoutes."""
    node_routes = routes_answer[routes_answer.Node == node]
    return node_routes.apply(
        lambda r: BgpRibRoute(
            vrf=r["VRF"],
            network=r["Network"],
            next_hop=r["Next_Hop"],
            protocol=r["Protocol"],
            as_path=r.get("AS_Path", []),
            metric=r["Metric"],
            local_preference=r["Local_Pref"],
            communities=r.get("Communities", []),
            origin_protocol=r.get("Origin_Protocol"),
            origin_type=r["Origin_Type"],
            weight=r["Weight"],
            tag=r.get("Tag"),
            originator_id=r.get("Originator_Id"),
        ),
        axis=1,
    ).values.tolist()


def get_batfish_evpn_routes(
    routes_answer: pd.DataFrame, node: str
) -> list[EvpnRibRoute]:
    """Extract EVPN routes for the given node and convert them into EvpnRibRoutes."""
    node_routes = routes_answer[routes_answer.Node == node]
    return node_routes.apply(
        lambda r: EvpnRibRoute(
            vrf=r["VRF"],
            network=r["Network"],
            route_distinguisher=r["Route_Distinguisher"],
            next_hop=r["Next_Hop"],
            protocol=r["Protocol"],
            as_path=r.get("AS_Path", []),
            metric=r["Metric"],
            local_preference=r["Local_Pref"],
            communities=tuple(r.get("Communities", [])),
            origin_protocol=r.get("Origin_Protocol"),
            origin_type=r["Origin_Type"],
            tag=r.get("Tag"),
        ),
        axis=1,
    ).values.tolist()


def get_batfish_bgp_sessions(
    bgp_session_status: pd.DataFrame, hostname: str
) -> list[BgpSessionState]:
    """Rows of Batfish's bgpSessionStatus answer for one node that have a peer
    address; an unnumbered session has none."""
    return [
        BgpSessionState(
            vrf=row["VRF"],
            remote_ip=str(row["Remote_IP"]),
            established=row["Established_Status"] == "ESTABLISHED",
        )
        for _, row in bgp_session_status.iterrows()
        if row["Node"] == hostname and pd.notna(row["Remote_IP"])
    ]


def get_batfish_ipsec_sessions(
    ipsec_session_status: pd.DataFrame, hostname: str
) -> list[IpsecSession]:
    """Rows of Batfish's ipsecSessionStatus answer for one node's tunnel
    interfaces.

    Tunnel_Interfaces is "<local> -> <remote>", or "Not Applicable" for a
    crypto map, which has no tunnel interface and is left out.
    """
    return [
        IpsecSession(
            tunnel_interface=row["Tunnel_Interfaces"].split(" -> ")[0],
            status=row["Status"],
        )
        for _, row in ipsec_session_status.iterrows()
        if row["Node"] == hostname and row["Tunnel_Interfaces"] != "Not Applicable"
    ]


def get_batfish_igp_adjacencies(
    ospf_edges: pd.DataFrame,
    eigrp_edges: pd.DataFrame,
    interface_properties: TableAnswer,
    hostname: str,
) -> list[IgpAdjacency]:
    """The edges of Batfish's ospfEdges and eigrpEdges answers that start at
    one node, with the local VRF and the remote addresses each needs from
    interfaceProperties."""
    interfaces = {
        (r["Interface"]["hostname"], r["Interface"]["interface"]): r
        for r in interface_properties.rows
    }
    adjacencies = []
    for protocol, edges in (("OSPF", ospf_edges), ("EIGRP", eigrp_edges)):
        for _, row in edges.iterrows():
            local, remote = row["Interface"], row["Remote_Interface"]
            if local.hostname != hostname:
                continue
            properties = interfaces[remote.hostname, remote.interface]
            remote_ips = [p.split("/")[0] for p in properties.get("All_Prefixes", [])]
            # All_Prefixes does not list the address an unnumbered interface
            # borrows: Primary_Address is "unnumbered:<source>:<address>".
            primary = properties.get("Primary_Address")
            if primary is not None and primary.startswith("unnumbered:"):
                remote_ips.insert(0, primary.rsplit(":", 1)[1])
            adjacencies.append(
                IgpAdjacency(
                    protocol=protocol,
                    vrf=interfaces[local.hostname, local.interface]["VRF"],
                    interface=local.interface,
                    neighbor_ips=tuple(remote_ips),
                )
            )
    return adjacencies


def get_batfish_vxlan_vnis(
    vxlan_vni_properties: pd.DataFrame, hostname: str
) -> list[VxlanVniProperties]:
    """Rows of Batfish's vxlanVniProperties answer for one node."""

    def _opt(value: Any) -> Any:
        return (
            None
            if value is None or (isinstance(value, float) and pd.isna(value))
            else value
        )

    vnis = []
    for _, row in vxlan_vni_properties.iterrows():
        if row["Node"] != hostname:
            continue
        flood = _opt(row.get("VTEP_Flood_List"))
        vlan = _opt(row.get("VLAN"))
        local = _opt(row.get("Local_VTEP_IP"))
        mcast = _opt(row.get("Multicast_Group"))
        vnis.append(
            VxlanVniProperties(
                node=row["Node"],
                vrf=row["VRF"],
                vni=int(row["VNI"]),
                vlan=None if vlan is None else int(vlan),
                local_vtep_ip=None if local is None else str(local),
                multicast_group=None if mcast is None else str(mcast),
                vtep_flood_list=(
                    None if flood is None else frozenset(str(ip) for ip in flood)
                ),
            )
        )
    return vnis


def get_batfish_evpn_l3_vnis(
    evpn_l3_vni_properties: pd.DataFrame, hostname: str
) -> list[EvpnL3Vni]:
    """Rows of Batfish's evpnL3VniProperties answer for one node."""
    return [
        EvpnL3Vni(node=row["Node"], vrf=row["VRF"], vni=int(row["VNI"]))
        for _, row in evpn_l3_vni_properties.iterrows()
        if row["Node"] == hostname
    ]


def get_batfish_undefined_references(
    undefined_references: pd.DataFrame, hostname: str
) -> list[UndefinedReference]:
    """Rows of Batfish's undefinedReferences answer for one node's config.

    The answer names the file, not the node; a lab's config files are
    configs/<hostname>/<file>.
    """
    refs = []
    for _, row in undefined_references.iterrows():
        parts = str(row["File_Name"]).split("/")
        if len(parts) < 2 or parts[0] != "configs" or parts[1].lower() != hostname:
            continue
        refs.append(
            UndefinedReference(
                struct_type=row["Struct_Type"],
                ref_name=row["Ref_Name"],
                context=row["Context"],
            )
        )
    return refs


def get_batfish_unused_structures(
    unused_structures: pd.DataFrame, hostname: str
) -> list[UnusedStructure]:
    """Rows of Batfish's unusedStructures answer for one node's config.

    The answer names the file in Source_Lines, not the node; a lab's config
    files are configs/<hostname>/<file>.
    """
    structs = []
    for _, row in unused_structures.iterrows():
        source = row["Source_Lines"]
        filename = source.filename if hasattr(source, "filename") else str(source)
        parts = str(filename).split("/")
        if len(parts) < 2 or parts[0] != "configs" or parts[1].lower() != hostname:
            continue
        structs.append(
            UnusedStructure(
                struct_type=row["Structure_Type"],
                struct_name=row["Structure_Name"],
            )
        )
    return structs


def get_batfish_isis_interface_timers(
    vi_model: Any, hostname: str
) -> list[IsisInterfaceLevelTimers]:
    """The IS-IS levels of each interface of one node in Batfish's viModel
    answer, with the hello interval and hold time Batfish has for them."""
    nodes: dict[str, Any] = {}
    for element in vi_model.get("answerElements", []):
        nodes.update(element.get("nodes") or {})
    config = next(
        (c for name, c in nodes.items() if name.lower() == hostname.lower()), None
    )
    if config is None:
        return []
    levels = []
    for name, iface in (config.get("interfaces") or {}).items():
        isis = iface.get("isis")
        if not isis:
            continue
        for level, key in ((1, "level1"), (2, "level2")):
            settings = isis.get(key)
            if settings is None:
                continue
            levels.append(
                IsisInterfaceLevelTimers(
                    node=hostname.lower(),
                    interface=name,
                    level=level,
                    hello_interval=settings.get("helloInterval"),
                    hold_time=settings.get("holdTime"),
                    mode=settings.get("mode"),
                )
            )
    return levels
