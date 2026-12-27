from lab_validation.parsers.nxos.commands.nve import (
    parse_show_nve_vni_ingress_replication,
)
from lab_validation.parsers.nxos.models.nve import NxosNveVniReplication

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
