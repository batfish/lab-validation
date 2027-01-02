import io
import json
import logging
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import attr
import pandas as pd
import pytest
from _pytest.config import Config
from pybatfish.client.session import Session
from pybatfish.datamodel.answer import TableAnswer
from pybatfish.datamodel.flow import HeaderConstraints
from pybatfish.datamodel.route import BgpRoute, BgpSessionProperties
from pybatfish.util import escape_name

from lab_tests.bf_getters import (
    answer_or_validation_error,
    batfish_answer_errors,
    get_batfish_bgp_routes,
    get_batfish_bgp_sessions,
    get_batfish_evpn_l3_vnis,
    get_batfish_evpn_routes,
    get_batfish_igp_adjacencies,
    get_batfish_interfaces,
    get_batfish_ipsec_sessions,
    get_batfish_isis_interface_timers,
    get_batfish_main_rib_routes,
    get_batfish_undefined_references,
    get_batfish_unused_structures,
    get_batfish_vxlan_vnis,
    get_vni_backed_ifaces,
)
from lab_tests.lab_getters import (
    get_connectivity_matrix,
    get_host_nos,
    snapshot_path,
)
from lab_tests.parse_warnings import (
    UNSUPPORTED_DETAIL,
    UnrecognizedLine,
    source_configs,
    validate_parse_warnings,
    validate_recognized_lines,
    validate_supported_lines,
)
from lab_tests.tacacs import device_tacacs_servers
from lab_validation.validators import (
    A10AcosValidator,
    AoscxValidator,
    AristaValidator,
    AsaValidator,
    CheckpointGaiaValidator,
    CumulusFrrValidator,
    FortiosValidator,
    FrrValidator,
    IosValidator,
    IosXrValidator,
    JunosValidator,
    NxosValidator,
    PanosValidator,
    SonicValidator,
    SrosValidator,
    Vendor,
)
from lab_validation.validators.batfish_models.runtime_data import SnapshotRuntimeData
from lab_validation.validators.ConnectivityValidator import validate_connectivity_matrix
from lab_validation.validators.utils.validation_utils import check_failures
from lab_validation.validators.vendor_validator import ValidationError, VendorValidator

CONNECTIVITY_FILENAME = "connectivity.yaml"
NETWORK_NAME_PREFIX = "lab_validation"
LAB_NAME_CONFIG_OPTION = "labname"

vendor_validators: dict[Vendor, Callable[[Path], VendorValidator]] = {
    Vendor.A10_ACOS: A10AcosValidator,
    Vendor.AOSCX: AoscxValidator,
    Vendor.ARISTA: AristaValidator,
    Vendor.CISCO_ASA: AsaValidator,
    Vendor.CHECKPOINTGAIA: CheckpointGaiaValidator,
    Vendor.CISCO_IOS: IosValidator,
    Vendor.CISCO_IOS_XE: IosValidator,
    Vendor.CISCO_NX: NxosValidator,
    Vendor.CISCO_XR: IosXrValidator,
    Vendor.CUMULUS: CumulusFrrValidator,
    Vendor.FORTIGATE: FortiosValidator,
    Vendor.FRR: FrrValidator,
    Vendor.JUNOS: JunosValidator,
    Vendor.NOKIA_SROS: SrosValidator,
    Vendor.PALOALTO: PanosValidator,
    Vendor.SONIC: SonicValidator,
}
logging.basicConfig(format="%(asctime)s %(levelname)s: %(message)s", level=logging.WARN)
logger = logging.getLogger("labvalidation")
logger.setLevel(logging.INFO)


##################
# Helper functions
##################


def is_sickbayed(
    host: str, test: str | None, test_list: Sequence[tuple[str, str]]
) -> bool:
    """
    Check if the specified host, and test are sickbayed.

    A test_list[i][1] value of `*` matches anything.
    """
    if test is None:
        return False
    for test_host, test_name in test_list:
        if (test_host == "*" or test_host == host) and (
            test_name == "*" or test_name == test
        ):
            return True
    return False


def get_vendor_validator(lab: str, host: str, vendor: Vendor) -> VendorValidator | None:
    if vendor not in vendor_validators:
        logger.warning("No validator available for vendor: %s", vendor)
        return None
    device_path = snapshot_path(lab) / "show" / host
    return vendor_validators[vendor](device_path)


def get_runtime_data(
    lab: str, validators: dict[str, VendorValidator | None]
) -> SnapshotRuntimeData:
    """Returns the runtime data for the given lab."""
    lab_nos = get_host_nos(lab)
    node_runtime_data = dict()
    for hostname, vendor in lab_nos:
        validator = validators[hostname]
        if validator is None:
            continue
        node_runtime_data[hostname] = validator.get_runtime_data()
    return SnapshotRuntimeData(runtimeData=node_runtime_data)


def init_lab(bf: Session, lab: str, validators: dict[str, VendorValidator]) -> str:
    """Initializes the given lab in the given Batfish session.

    :returns: the snapshot name
    """
    runtime_data = get_runtime_data(lab, validators)

    zipbytes = io.BytesIO()
    with zipfile.ZipFile(zipbytes, "w", zipfile.ZIP_DEFLATED) as sszip:
        # Write runtime data into zip with single top-level folder
        sszip.writestr(
            f"{lab}/batfish/runtime_data.json", json.dumps(attr.asdict(runtime_data))
        )
        # Copy configs only into zip with single top-level folder structure
        for file in snapshot_path(lab).glob("configs/**/*"):
            if file.is_file():
                # Create path within single top-level folder
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)
        for file in snapshot_path(lab).glob("batfish/*"):
            if file.is_file():
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)
        for file in snapshot_path(lab).glob("checkpoint_management/**/*"):
            if file.is_file():
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)
        for file in snapshot_path(lab).glob("aws_configs/**/*"):
            if file.is_file():
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)
        for file in snapshot_path(lab).glob("sonic_configs/**/*"):
            if file.is_file():
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)
        for file in snapshot_path(lab).glob("hosts/**/*"):
            if file.is_file():
                name = f"{lab}/" + str(file.relative_to(snapshot_path(lab)))
                sszip.write(file, arcname=name)

    # Reset position to beginning for reading
    zipbytes.seek(0)
    bf.init_snapshot(
        zipbytes,
        name=lab,
        overwrite=True,
    )
    return lab


##########
# Fixtures
##########


@pytest.fixture(scope="module")
def bf(pytestconfig: Config):
    """Pybatfish session for OSS Batfish."""
    # Use OSS Batfish (assumes local Batfish service running on default port)
    bf = Session()
    LAB_NET_NAME = (
        f"{NETWORK_NAME_PREFIX}_{pytestconfig.getoption(LAB_NAME_CONFIG_OPTION)}"
    )

    bf.set_network(LAB_NET_NAME)
    yield bf
    # Note: OSS Batfish doesn't support delete_network, so we skip cleanup


@pytest.fixture(scope="module")
def validators(pytestconfig) -> dict[str, VendorValidator]:
    lab = pytestconfig.getoption(LAB_NAME_CONFIG_OPTION)
    lab_nos = get_host_nos(lab)
    validators = {}
    for hostname, vendor in lab_nos:
        validators[hostname] = get_vendor_validator(lab, hostname, vendor)
    return validators


@pytest.fixture(scope="module")
def snapshot(bf, pytestconfig, validators: dict[str, VendorValidator]) -> str:
    """Guarantees a lab with a given name is initialized in batfish

    :returns the snapshot name
    """
    return init_lab(bf, pytestconfig.getoption(LAB_NAME_CONFIG_OPTION), validators)


@pytest.fixture(scope="module")
def node_properties(bf, snapshot) -> pd.DataFrame:
    """Grabs node properties used in tests for the given snapshot.

    :returns the node properties answer frame.
    """
    props = {
        "Configuration_Format",
        "TACACS_Servers",
    }
    return (
        bf.q.nodeProperties(properties=",".join(props), question_name="nodep")
        .answer(snapshot=snapshot)
        .frame()
    )


@pytest.fixture(scope="module")
def interface_properties(bf, snapshot) -> TableAnswer:
    """Grabs interface properties used in tests for the given snapshot.

    :returns the interface properties answer frame.
    """
    props = {
        "Access_VLAN",
        "Active",
        "Admin_Up",
        "All_Prefixes",
        "Allowed_VLANs",
        "Bandwidth",
        "Description",
        "Encapsulation_VLAN",
        "Interface_Type",
        "MTU",
        "Native_VLAN",
        "Primary_Address",
        "Speed",
        "Spanning_Tree_Portfast",
        "Switchport",
        "Switchport_Mode",
        "VRF",
    }
    return answer_or_validation_error(
        bf.q.interfaceProperties(properties=",".join(props), question_name="intp"),
        snapshot,
        bf,
    )


@pytest.fixture(scope="module")
def vni_ifaces(bf, snapshot, interface_properties) -> dict[str, set[str]]:
    """VLAN/IRB interface names with VNI backing per node (L2 and L3 VNIs)."""
    l2_vni_props = answer_or_validation_error(
        bf.q.vxlanVniProperties(question_name="vxlan"), snapshot, bf
    ).frame()
    return get_vni_backed_ifaces(interface_properties, l2_vni_props)


@pytest.fixture(scope="module")
def ip_owners(bf, snapshot) -> pd.DataFrame:
    """Grabs IP Owners for the given snapshot.

    :returns the IP owners answer frame.
    """
    return answer_or_validation_error(
        bf.q.ipOwners(question_name="ipo"), snapshot, bf
    ).frame()


@pytest.fixture(scope="module")
def main_rib_routes(bf, snapshot) -> pd.DataFrame:
    """Grabs Routes (main RIB) for the given snapshot.

    :returns the routes answer.
    """
    return answer_or_validation_error(
        bf.q.routes(question_name="routes"), snapshot, bf
    ).frame()


@pytest.fixture(scope="module")
def bgp_rib_routes(bf, snapshot) -> pd.DataFrame:
    """Grabs Routes (BGP RIB) for the given snapshot.

    :returns the BGP routes answer.
    """
    return answer_or_validation_error(
        bf.q.routes(rib="bgp", question_name="bgp_routes"), snapshot, bf
    ).frame()


@pytest.fixture(scope="module")
def bgp_session_status(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's BGP sessions and whether each is established."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.bgpSessionStatus(question_name="bgp_sessions"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def ipsec_session_status(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's IPsec sessions and the status of each."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.ipsecSessionStatus(question_name="ipsec_sessions"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def ospf_edges(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's OSPF adjacencies."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.ospfEdges(question_name="ospf_edges"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def eigrp_edges(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's EIGRP adjacencies."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.eigrpEdges(question_name="eigrp_edges"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def vxlan_vni_properties(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's L2 VNIs, with the flood list each is left with after the data plane."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.vxlanVniProperties(question_name="vxlan_vnis"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def evpn_l3_vni_properties(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's EVPN L3 VNIs, which vxlanVniProperties does not list."""
    frame: pd.DataFrame = answer_or_validation_error(
        bf.q.evpnL3VniProperties(question_name="evpn_l3_vnis"), snapshot, bf
    ).frame()
    return frame


@pytest.fixture(scope="module")
def evpn_rib_routes(bf, snapshot) -> pd.DataFrame:
    """Grabs Routes (EVPN RIB) for the given snapshot.

    :returns the EVPN routes answer.
    """
    return answer_or_validation_error(
        bf.q.routes(rib="evpn", question_name="evpn_routes"), snapshot, bf
    ).frame()


################################################
# Actual tests start here.
# Parameter naming convention must be followed.
################################################


def test_configuration_format(
    hostname: str,
    vendor: Vendor,
    node_properties: pd.DataFrame,
    ip_owners: pd.DataFrame,
):
    vendor_to_cf = {
        Vendor.A10_ACOS: {"A10_ACOS"},
        Vendor.AOSCX: {"CISCO_IOS"},
        Vendor.ARISTA: {"ARISTA"},
        Vendor.AWS: {"AWS"},
        Vendor.CHECKPOINTGAIA: {"CHECK_POINT_GATEWAY"},
        Vendor.CISCO_ASA: {"CISCO_ASA"},
        Vendor.CISCO_IOS: {"CISCO_IOS"},
        Vendor.CISCO_IOS_XE: {"CISCO_IOS"},
        Vendor.CISCO_NX: {"CISCO_NX"},
        Vendor.CISCO_XR: {"CISCO_IOS_XR"},
        Vendor.CUMULUS: {"CUMULUS_CONCATENATED"},
        Vendor.FORTIGATE: {"FORTIOS"},
        Vendor.FRR: {"CUMULUS_CONCATENATED"},
        Vendor.JUNOS: {"FLAT_JUNIPER", "JUNIPER", "JUNIPER_SWITCH"},
        Vendor.NOKIA_SROS: {"NOKIA_SROS"},
        Vendor.PALOALTO: {"PALO_ALTO"},
        Vendor.SONIC: {"SONIC"},
        Vendor.UBUNTU: {"HOST"},
    }
    assert vendor in vendor_to_cf

    # Skipping test for internet node (8.8.8.8). No need to check the configuration format for internet node.
    if hostname == "8.8.8.8":
        pytest.skip(f"{hostname} represents internet")

    # During AWS data collection, ip address is being used as identifier for host.
    # so, converting ip --> hostname, E.g. 10.1.1.1 --> i-03382dae997e32485
    if vendor is Vendor.AWS:
        ipo = ip_owners[ip_owners.IP == hostname]
        hostname = ipo["Node"].values[0]

    cf_col = node_properties[
        node_properties.Node == hostname.lower()
    ].Configuration_Format

    if len(cf_col) == 0:
        raise ValidationError(
            f"Host {hostname} of vendor {vendor} is not available in batfish"
        )
    elif len(cf_col) > 1:
        raise ValidationError(
            f"Found multiple nodes with hostname {hostname} in batfish"
        )

    cf = cf_col.iloc[0]
    if cf not in vendor_to_cf[vendor]:
        raise ValidationError(
            f"Host {hostname} of vendor {vendor} has wrong Batfish configuration format {cf}"
        )


def test_interface_properties(
    snapshot: str,
    hostname: str,
    vendor: Vendor,
    interface_properties: TableAnswer,
    vni_ifaces: dict[str, set[str]],
    validators: dict[str, VendorValidator | None],
):
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_interfaces = get_batfish_interfaces(interface_properties, hostname.lower())
    node_vni_ifaces = vni_ifaces.get(hostname.lower(), set())

    result = validator.validate_interface_properties(
        batfish_interfaces, node_vni_ifaces
    )
    check_failures(result)


def test_main_rib_routes(
    snapshot: str,
    hostname: str,
    vendor: Vendor,
    main_rib_routes: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
):
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_routes = get_batfish_main_rib_routes(main_rib_routes, hostname.lower())

    result = validator.validate_main_rib_routes(batfish_routes)
    check_failures(result)


def test_bgp_rib_routes(
    snapshot: str,
    hostname: str,
    vendor: Vendor,
    bgp_rib_routes: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
):
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_routes = get_batfish_bgp_routes(bgp_rib_routes, hostname.lower())

    result = validator.validate_bgp_rib_routes(batfish_routes)
    check_failures(result)


def test_bgp_sessions(
    hostname: str,
    vendor: Vendor,
    bgp_session_status: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each BGP session is established in Batfish if and only if it is on the
    device."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_sessions = get_batfish_bgp_sessions(bgp_session_status, hostname.lower())
    result = validator.validate_bgp_sessions(batfish_sessions)
    if result is None:
        pytest.skip(f"No BGP neighbor data for {hostname}")
        return
    check_failures(result)


def test_ipsec_sessions(
    hostname: str,
    vendor: Vendor,
    ipsec_session_status: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each IPsec tunnel is up in Batfish if and only if it is on the device."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_sessions = get_batfish_ipsec_sessions(
        ipsec_session_status, hostname.lower()
    )
    result = validator.validate_ipsec_sessions(batfish_sessions)
    if result is None:
        pytest.skip(f"No IPsec tunnel data for {hostname}")
        return
    check_failures(result)


def test_igp_adjacencies(
    hostname: str,
    vendor: Vendor,
    validators: dict[str, VendorValidator | None],
    request: pytest.FixtureRequest,
) -> None:
    """The device and Batfish have the same OSPF and EIGRP adjacencies."""
    validator = validators[hostname]
    # ospfEdges fails when Batfish cannot compute the snapshot's data plane,
    # so other vendors skip before asking.
    if validator is None or vendor not in (
        Vendor.ARISTA,
        Vendor.CISCO_IOS,
        Vendor.CISCO_IOS_XE,
        Vendor.CISCO_NX,
        Vendor.JUNOS,
    ):
        pytest.skip(f"OSPF and EIGRP neighbors are not compared for {vendor}")
        return

    batfish = get_batfish_igp_adjacencies(
        request.getfixturevalue("ospf_edges"),
        request.getfixturevalue("eigrp_edges"),
        request.getfixturevalue("interface_properties"),
        hostname.lower(),
    )
    result = validator.validate_igp_adjacencies(batfish)
    if result is None:
        pytest.skip(f"No OSPF or EIGRP neighbor data for {hostname}")
        return
    check_failures(result)


def test_evpn_rib_routes(
    snapshot: str,
    hostname: str,
    vendor: Vendor,
    evpn_rib_routes: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
):
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_routes = get_batfish_evpn_routes(evpn_rib_routes, hostname.lower())

    result = validator.validate_evpn_rib_routes(batfish_routes)
    if result is None:
        pytest.skip(f"No EVPN route data for {hostname}")
        return
    check_failures(result)


def test_vxlan_vni_properties(
    hostname: str,
    vendor: Vendor,
    vxlan_vni_properties: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each L2 VNI floods BUM traffic to the VTEPs the device replicates to."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_vnis = get_batfish_vxlan_vnis(vxlan_vni_properties, hostname.lower())
    result = validator.validate_vxlan_vni_properties(batfish_vnis)
    if result is None:
        pytest.skip(f"No VNI data for {hostname}")
        return
    check_failures(result)


def test_vxlan_l3_vnis(
    hostname: str,
    vendor: Vendor,
    evpn_l3_vni_properties: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each L3 VNI the device has up is a VNI of Batfish's, in the same VRF."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    batfish_vnis = get_batfish_evpn_l3_vnis(evpn_l3_vni_properties, hostname.lower())
    result = validator.validate_vxlan_l3_vnis(batfish_vnis)
    if result is None:
        pytest.skip(f"No L3 VNI data for {hostname}")
        return
    check_failures(result)


@pytest.fixture(scope="module")
def undefined_references(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's references to structures it found no definition of."""
    frame: pd.DataFrame = bf.q.undefinedReferences().answer(snapshot=snapshot).frame()
    return frame


def test_undefined_references(
    hostname: str,
    vendor: Vendor,
    undefined_references: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each structure Batfish reports undefined is one the device lacks too.

    A device can have structures its running configuration does not show,
    such as access lists the software defines on its own.
    """
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    refs = get_batfish_undefined_references(undefined_references, hostname.lower())
    result = validator.validate_undefined_references(refs)
    if result is None:
        pytest.skip(f"No device data on defined structures for {hostname}")
        return
    check_failures(result)


@pytest.fixture(scope="module")
def unused_structures(bf: Session, snapshot: str) -> pd.DataFrame:
    """Batfish's structures that nothing in their node's config references."""
    frame: pd.DataFrame = bf.q.unusedStructures().answer(snapshot=snapshot).frame()
    return frame


def test_unused_structures(
    hostname: str,
    vendor: Vendor,
    unused_structures: pd.DataFrame,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each structure Batfish reports unused is one the device does not use."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    structs = get_batfish_unused_structures(unused_structures, hostname.lower())
    result = validator.validate_unused_structures(structs)
    if result is None:
        pytest.skip(f"No device data on structures in use for {hostname}")
        return
    check_failures(result)


@pytest.fixture(scope="module")
def vi_model(bf: Session, snapshot: str) -> Any:
    """Batfish's vendor-independent model of each node, as JSON."""
    return answer_or_validation_error(
        bf.q.viModel(question_name="vimodel"), snapshot, bf
    )


def test_isis_interface_timers(
    hostname: str,
    vendor: Vendor,
    vi_model: Any,
    validators: dict[str, VendorValidator | None],
) -> None:
    """Each IS-IS interface level has the hello interval and hold time the
    device uses on it."""
    validator = validators[hostname]
    if validator is None:
        pytest.skip(f"Vendor {vendor} has no validator")
        return

    levels = get_batfish_isis_interface_timers(vi_model, hostname.lower())
    result = validator.validate_isis_interface_timers(levels)
    if result is None:
        pytest.skip(f"No IS-IS interface timer data for {hostname}")
        return
    check_failures(result)


# TODO: Re-enable connectivity tests when ConnectivityValidator is ported
# def test_connectivity(...):
#     pass


def test_connectivity_matrix(bf: Session, pytestconfig: Config, request) -> None:
    """Each flow in show/connectivity.yaml has the device's disposition in
    Batfish's traceroute."""
    matrix = get_connectivity_matrix(pytestconfig.getoption(LAB_NAME_CONFIG_OPTION))
    if matrix is None:
        pytest.skip("No connectivity matrix")
    snapshot = request.getfixturevalue("snapshot")
    # The validator answers its own questions.
    with batfish_answer_errors("traceroute", snapshot, bf):
        mismatches = validate_connectivity_matrix(bf, snapshot, matrix)
    if mismatches:
        raise ValidationError("\n".join(mismatches), mismatches)


def test_vi_model(bf: Session, snapshot: str) -> None:
    """Tests that the VI Model question runs successfully."""
    bf.set_snapshot(snapshot)
    bf.q.viModel().answer()


def test_routing_policy_matches(
    bf: Session, snapshot: str, pytestconfig: Config
) -> None:
    """Compare Batfish's routing policy decisions with the device's.

    validation/routing_policy_matches.json may name a node, a list of prefixes,
    and, for each of the node's policies, the prefixes the device accepted
    through it. Batfish's testRoutePolicies must permit those and deny the rest.

    It may also hold "cases", each one route through one policy, with what the
    device did to it:

        {"node": "r1", "policy": "P2_OUT", "direction": "out",
         "route": {"network": "10.1.0.0/24", "asPath": [65001], ...},
         "session": {"localAs": 65000, "remoteAs": 65002,
                     "localIp": "10.0.2.0", "remoteIp": "10.0.2.1"},
         "action": "PERMIT", "output": {"metric": 201},
         "device": "show/p2/... line 57"}

    "route" holds BgpRoute's fields (protocol defaults to bgp, originatorIp to
    192.0.2.1, originType to igp). "session" is optional and is given to
    testRoutePolicies as bgpSessionProperties. "output" holds the attributes,
    by BgpRoute's field names, that the device gave the route; Batfish's
    output route must have the same values. "device" says where in the
    collected output the device's result is, and is not read.
    """
    path = (
        snapshot_path(pytestconfig.getoption(LAB_NAME_CONFIG_OPTION))
        / "validation"
        / "routing_policy_matches.json"
    )
    if not path.exists():
        pytest.skip("No routing policy cases")
    spec = json.loads(path.read_text())
    mismatches = []
    if "policies" in spec:
        routes = [
            BgpRoute(
                network=prefix,
                originatorIp="192.0.2.1",
                originType="igp",
                protocol="bgp",
            )
            for prefix in spec["routes"]
        ]
        rows = answer_or_validation_error(
            bf.q.testRoutePolicies(
                nodes=escape_name(spec["node"]),
                policies=",".join(escape_name(name) for name in spec["policies"]),
                inputRoutes=routes,
                direction="in",
            ),
            snapshot,
            bf,
        ).frame()
        assert len(rows) == len(routes) * len(spec["policies"])
        for row in rows.itertuples():
            prefix = row.Input_Route.network
            expected = (
                "PERMIT" if prefix in spec["policies"][row.Policy_Name] else "DENY"
            )
            if row.Action != expected:
                mismatches.append(
                    f"{row.Policy_Name} {prefix}: device {expected}, Batfish {row.Action}"
                )
    for case in spec.get("cases", []):
        mismatches.extend(_routing_policy_case_mismatches(bf, snapshot, case))
    if mismatches:
        raise ValidationError("\n".join(mismatches), mismatches)


def _routing_policy_case_mismatches(
    bf: Session, snapshot: str, case: dict[str, Any]
) -> list[str]:
    """Runs one case of routing_policy_matches.json and returns its mismatches."""
    route = BgpRoute(
        **{
            "originatorIp": "192.0.2.1",
            "originType": "igp",
            "protocol": "bgp",
            **case["route"],
        }
    )
    kwargs: dict[str, Any] = {}
    if "session" in case:
        kwargs["bgpSessionProperties"] = BgpSessionProperties(**case["session"])
    # A policy Batfish cannot evaluate fails the question: a ValidationError,
    # so that a sickbay entry can expect it.
    rows = answer_or_validation_error(
        bf.q.testRoutePolicies(
            nodes=escape_name(case["node"]),
            policies=escape_name(case["policy"]),
            inputRoutes=[route],
            direction=case["direction"],
            **kwargs,
        ),
        snapshot,
        bf,
    ).frame()
    label = f"{case['node']} {case['policy']} {case['direction']} {route.network}"
    if len(rows) != 1:
        return [f"{label}: Batfish returned {len(rows)} rows, expected 1"]
    row = rows.iloc[0]
    if row["Action"] != case["action"]:
        return [f"{label}: device {case['action']}, Batfish {row['Action']}"]
    out = row["Output_Route"]
    return [
        f"{label}: {key} device {value}, Batfish {getattr(out, key, None)}"
        for key, value in case.get("output", {}).items()
        if getattr(out, key, None) != value
    ]


def test_filter_matches(
    bf: Session,
    snapshot: str,
    hostname: str,
    vendor: Vendor,
    pytestconfig: Config,
) -> None:
    """Compare Batfish's filter decisions with the device's for given packets.

    validation/filter_matches.json lists, per node, packets and the action the
    device took on each in a named filter, as the device itself reported it
    (for Cisco ASA, its packet-tracer; checks.yaml asserts the same verdicts on
    the live device before collection with packet_tracer checks). Each case is
    {"filter": name, "headers": HeaderConstraints fields, "action": "PERMIT" or
    "DENY"}, and optionally "start_location", a location specifier such as
    "@enter(fw[ge-0/0/0.0])" for the interface the packet arrived on: without
    one, Batfish starts the packet at the device itself (and in each of its
    VRFs), which a filter such as a Junos zone's security policy ACL treats
    as traffic the device originated. Batfish's testFilters must give the
    same action.
    """
    path = (
        snapshot_path(pytestconfig.getoption(LAB_NAME_CONFIG_OPTION))
        / "validation"
        / "filter_matches.json"
    )
    if not path.exists():
        pytest.skip("No filter cases")
    cases = json.loads(path.read_text()).get(hostname, [])
    if not cases:
        pytest.skip(f"No filter cases for {hostname}")
    mismatches = []
    for case in cases:
        start = (
            {"startLocation": case["start_location"]}
            if "start_location" in case
            else {}
        )
        rows = (
            bf.q.testFilters(
                headers=HeaderConstraints(**case["headers"]),
                nodes=escape_name(hostname.lower()),
                filters=escape_name(case["filter"]),
                **start,
            )
            .answer(snapshot=snapshot)
            .frame()
        )
        if len(rows) != 1:
            mismatches.append(
                f"{case['filter']} {case['headers']}: Batfish returned "
                f"{len(rows)} rows, expected 1 (does the filter exist?)"
            )
            continue
        row = rows.iloc[0]
        if row.Action != case["action"]:
            mismatches.append(
                f"{case['filter']} {case.get('start_location', '')} "
                f"{case['headers']}: device {case['action']}, "
                f"Batfish {row.Action} (line: {row.Line_Content})"
            )
    if mismatches:
        raise ValidationError("\n".join(mismatches), mismatches)


@pytest.fixture(scope="module")
def parse_warning_spec(pytestconfig: Config) -> dict | None:
    """Load parse_warnings.yaml if present."""
    import yaml

    lab = pytestconfig.getoption(LAB_NAME_CONFIG_OPTION)
    warnings_path = snapshot_path(lab) / "validation" / "parse_warnings.yaml"
    if not warnings_path.exists():
        return None
    with open(warnings_path) as f:
        return yaml.safe_load(f)


@pytest.fixture(scope="module")
def host_redflag_details(bf: Session, snapshot: str) -> dict[str, list[str]]:
    """Map hostname to its red flag warning details."""
    bf.set_snapshot(snapshot)
    issues = bf.q.initIssues().answer().frame()

    parse_warnings = issues[issues["Type"] == "Parse warning (redflag)"]
    if parse_warnings.empty:
        return {}
    result: dict[str, list[str]] = {}
    for _, row in parse_warnings.iterrows():
        nodes = row.get("Nodes")
        source_lines = row.get("Source_Lines")
        if nodes:
            for node in nodes:
                result.setdefault(node, []).append(row["Details"])
        elif source_lines:
            for file_lines in source_lines:
                filename = (
                    file_lines.filename
                    if hasattr(file_lines, "filename")
                    else str(file_lines)
                )
                parts = filename.split("/")
                if len(parts) >= 2 and parts[0] == "configs":
                    result.setdefault(parts[1], []).append(row["Details"])
    return result


def test_parse_warnings(
    hostname: str,
    vendor: Vendor,
    parse_warning_spec: dict | None,
    host_redflag_details: dict[str, list[str]],
) -> None:
    """Assert the fatal and risky warnings declared in parse_warnings.yaml.

    By default every host is asserted to produce zero FATAL parse warnings.
    Snapshots that intentionally exhibit FATAL warnings (e.g., snapshots that
    exist to verify parser rejection) opt in via validation/parse_warnings.yaml
    using ``expects_fatal_warning`` entries. ``expects_risky_warning`` asserts
    RISK warnings. ``strict: true`` also rejects extra red flag warnings.
    Snapshots with known-failing hosts suppress them via validation/sickbay.yaml.
    """
    validate_parse_warnings(
        hostname,
        parse_warning_spec or {},
        host_redflag_details.get(hostname, []),
    )


def _lines_with_parse_warning(
    bf: Session, snapshot: str, details: str
) -> dict[str, list[UnrecognizedLine]]:
    """Map hostname to each config line with the parse warning *details*."""
    bf.set_snapshot(snapshot)
    issues = bf.q.initIssues().answer().frame()
    rows = issues[(issues["Type"] == "Parse warning") & (issues["Details"] == details)]
    result: dict[str, list[UnrecognizedLine]] = {}
    for _, row in rows.iterrows():
        for file_lines in row.get("Source_Lines") or []:
            parts = file_lines.filename.split("/")
            if len(parts) >= 2 and parts[0] in ("configs", "sonic_configs"):
                result.setdefault(parts[1], []).append(
                    UnrecognizedLine(
                        str(row["Line_Text"]),
                        file_lines.filename,
                        tuple(file_lines.lines),
                    )
                )
    return result


@pytest.fixture(scope="module")
def host_unrecognized_lines(
    bf: Session, snapshot: str
) -> dict[str, list[UnrecognizedLine]]:
    """Map hostname to each config line Batfish reports as unrecognized."""
    return _lines_with_parse_warning(bf, snapshot, "This syntax is unrecognized")


@pytest.fixture(scope="module")
def host_unsupported_lines(
    bf: Session, snapshot: str
) -> dict[str, list[UnrecognizedLine]]:
    """Map hostname to each config line Batfish reports as not supported."""
    return _lines_with_parse_warning(bf, snapshot, UNSUPPORTED_DETAIL)


def test_recognized_lines(
    pytestconfig: Config,
    hostname: str,
    vendor: Vendor,
    parse_warning_spec: dict | None,
    host_unrecognized_lines: dict[str, list[UnrecognizedLine]],
) -> None:
    """Assert that Batfish recognizes the config lines that the lab is about.

    A line of the collected config that Batfish reports unrecognized fails the
    test if it is also in the host's file in ``source/configs/``, or if an
    ``expects_recognized`` entry in parse_warnings.yaml names it. See
    ``validate_recognized_lines``.
    """
    lab = snapshot_path(pytestconfig.getoption(LAB_NAME_CONFIG_OPTION))
    spec = parse_warning_spec or {}
    if not source_configs(lab, hostname) and not any(
        e["host"] == hostname for e in spec.get("expects_recognized", [])
    ):
        pytest.skip(f"no source config or expects_recognized entries for {hostname}")
    validate_recognized_lines(
        lab, hostname, vendor, spec, host_unrecognized_lines.get(hostname, [])
    )


def test_supported_lines(
    hostname: str,
    vendor: Vendor,
    parse_warning_spec: dict | None,
    host_unsupported_lines: dict[str, list[UnrecognizedLine]],
) -> None:
    """Assert that Batfish models the config lines that the lab says it must.

    A line of the collected config that contains the text of an
    ``expects_supported`` entry for the host in parse_warnings.yaml fails the
    test if Batfish gives it the warning "This feature is not currently
    supported". See ``validate_supported_lines``.
    """
    spec = parse_warning_spec or {}
    if not any(e["host"] == hostname for e in spec.get("expects_supported", [])):
        pytest.skip(f"no expects_supported entries for {hostname}")
    validate_supported_lines(hostname, spec, host_unsupported_lines.get(hostname, []))


def test_tacacs_servers(
    hostname: str,
    vendor: Vendor,
    node_properties: pd.DataFrame,
    pytestconfig: Config,
) -> None:
    """Compare the device's TACACS+ servers with Batfish's TACACS_Servers.

    Runs for Arista nodes whose `show tacacs | json` was collected and Cisco
    ASA nodes whose `show aaa-server` was collected.
    """
    if vendor not in (Vendor.ARISTA, Vendor.CISCO_ASA):
        pytest.skip(f"TACACS+ servers are not collected for {vendor}")
    lab = pytestconfig.getoption(LAB_NAME_CONFIG_OPTION)
    device = device_tacacs_servers(snapshot_path(lab) / "show" / hostname)
    if device is None:
        pytest.skip(f"the TACACS+ servers were not collected for {hostname}")
    rows = node_properties[node_properties.Node == hostname.lower()]
    if rows.empty:
        raise ValidationError(f"Host {hostname} is not available in batfish")
    batfish = set(rows.iloc[0].TACACS_Servers or [])
    if device != batfish:
        raise ValidationError(
            f"TACACS+ servers for {hostname}: device {sorted(device)}, "
            f"Batfish {sorted(batfish)}"
        )


# TODO: Re-enable when reachability verification logic is ported from Batfish
# def test_reachability_verifier(bf: Session, snapshot: str) -> None:
#     """Tests that the Reachability Verifier finds no bugs."""
#     bf.set_snapshot(snapshot)
#     assert_zero_results(bf.q.reachabilityVerifier().answer())
