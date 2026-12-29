from lab_validation.parsers.nxos.commands.nve import (
    parse_show_nve_vni,
    parse_show_nve_vni_ingress_replication,
)
from lab_validation.parsers.nxos.models.nve import NxosNveVni, NxosNveVniReplication

_OUTPUT = """\
Interface VNI      Replication List  Source  Up Time
--------- -------- ----------------- ------- -------

nve1      5010     2.2.2.2           BGP-IMET 00:00:27
                   3.3.3.3           BGP-IMET 00:00:20
nve1      5020     192.0.2.99        CLI     00:00:07
nve1      5030
"""


def test_parse_show_nve_vni_ingress_replication() -> None:
    assert parse_show_nve_vni_ingress_replication(_OUTPUT) == [
        NxosNveVniReplication(
            interface="nve1",
            vni=5010,
            replication_list={"2.2.2.2": "BGP-IMET", "3.3.3.3": "BGP-IMET"},
        ),
        NxosNveVniReplication(
            interface="nve1", vni=5020, replication_list={"192.0.2.99": "CLI"}
        ),
        NxosNveVniReplication(interface="nve1", vni=5030, replication_list={}),
    ]


def test_parse_show_nve_vni_ingress_replication_no_table() -> None:
    rejected = "                  ^\n% Invalid command at '^' marker.\n"
    assert parse_show_nve_vni_ingress_replication(rejected) is None
    assert parse_show_nve_vni_ingress_replication("") is None


_SHOW_NVE_VNI = """\
Codes: CP - Control Plane        DP - Data Plane
       UC - Unconfigured         SA - Suppress ARP
       S-ND - Suppress ND
       SU - Suppress Unknown Unicast
       Xconn - Crossconnect
       MS-IR - Multisite Ingress Replication
       HYB - Hybrid IRB mode

Interface VNI      Multicast-group   State Mode Type [BD/VRF]      Flags
--------- -------- ----------------- ----- ---- ------------------ -----
nve1      10010    239.1.1.10        Up    CP   L2 [10]
nve1      10020    UnicastBGP        Up    CP   L2 [20]            SA
nve1      50999    n/a               Up    CP   L3 [TENANT]
"""


def test_parse_show_nve_vni() -> None:
    assert parse_show_nve_vni(_SHOW_NVE_VNI) == [
        NxosNveVni(
            interface="nve1",
            vni=10010,
            multicast_group="239.1.1.10",
            state="Up",
            mode="CP",
            vni_type="L2",
            bd_or_vrf="10",
            flags="",
        ),
        NxosNveVni(
            interface="nve1",
            vni=10020,
            multicast_group="UnicastBGP",
            state="Up",
            mode="CP",
            vni_type="L2",
            bd_or_vrf="20",
            flags="SA",
        ),
        NxosNveVni(
            interface="nve1",
            vni=50999,
            multicast_group="n/a",
            state="Up",
            mode="CP",
            vni_type="L3",
            bd_or_vrf="TENANT",
            flags="",
        ),
    ]


def test_parse_show_nve_vni_no_table() -> None:
    rejected = "                  ^\n% Invalid command at '^' marker.\n"
    assert parse_show_nve_vni(rejected) is None
