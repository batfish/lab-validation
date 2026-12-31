import unittest
from unittest.mock import MagicMock

import pandas as pd
import requests
from pybatfish.datamodel import FileLines
from pybatfish.datamodel.answer import TableAnswer
from pybatfish.datamodel.primitives import Interface
from pybatfish.exception import BatfishException

from lab_tests.bf_getters import (
    BatfishAnswerError,
    answer_or_validation_error,
    get_batfish_bgp_sessions,
    get_batfish_evpn_l3_vnis,
    get_batfish_igp_adjacencies,
    get_batfish_ipsec_sessions,
    get_batfish_isis_interface_timers,
    get_batfish_prefix_lists,
    get_batfish_unused_structures,
)
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.batfish_models.vxlan import EvpnL3Vni
from lab_validation.validators.vendor_validator import ValidationError


class TestGetBatfishBgpSessions(unittest.TestCase):
    def test_rows_of_one_node_with_a_peer_address(self) -> None:
        columns = ["Node", "VRF", "Remote_IP", "Established_Status"]
        frame = pd.DataFrame(
            [
                ["r1", "default", "10.0.0.1", "ESTABLISHED"],
                ["r1", "BLUE", "10.0.0.3", "NOT_COMPATIBLE"],
                ["r1", "default", None, "ESTABLISHED"],
                ["r2", "default", "10.0.0.0", "ESTABLISHED"],
            ],
            columns=columns,
        )
        self.assertEqual(
            get_batfish_bgp_sessions(frame, "r1"),
            [
                BgpSessionState(vrf="default", remote_ip="10.0.0.1", established=True),
                BgpSessionState(vrf="BLUE", remote_ip="10.0.0.3", established=False),
            ],
        )


class TestGetBatfishIpsecSessions(unittest.TestCase):
    def test_tunnel_interface_rows_of_one_node(self) -> None:
        frame = pd.DataFrame(
            [
                ["r1", "Tunnel0 -> Tunnel1", "IPSEC_SESSION_ESTABLISHED"],
                ["r1", "Tunnel2 -> None", "MISSING_END_POINT"],
                ["r1", "Not Applicable", "IPSEC_SESSION_ESTABLISHED"],
                ["r2", "Tunnel1 -> Tunnel0", "IPSEC_SESSION_ESTABLISHED"],
            ],
            columns=["Node", "Tunnel_Interfaces", "Status"],
        )
        self.assertEqual(
            get_batfish_ipsec_sessions(frame, "r1"),
            [
                IpsecSession(
                    tunnel_interface="Tunnel0", status="IPSEC_SESSION_ESTABLISHED"
                ),
                IpsecSession(tunnel_interface="Tunnel2", status="MISSING_END_POINT"),
            ],
        )


class TestGetBatfishEvpnL3Vnis(unittest.TestCase):
    def test_rows_of_one_node(self) -> None:
        frame = pd.DataFrame(
            [
                {"Node": "leaf1", "VRF": "TENANT", "VNI": 50999},
                {"Node": "leaf2", "VRF": "TENANT", "VNI": 50999},
            ]
        )
        self.assertEqual(
            get_batfish_evpn_l3_vnis(frame, "leaf1"),
            [EvpnL3Vni(node="leaf1", vrf="TENANT", vni=50999)],
        )


class TestAnswerOrValidationError(unittest.TestCase):
    def test_returns_the_answer(self) -> None:
        question = MagicMock()
        self.assertIs(
            answer_or_validation_error(question, "snap"), question.answer.return_value
        )
        question.answer.assert_called_once_with(snapshot="snap")

    def test_batfish_failures_are_validation_errors(self) -> None:
        for error in (BatfishException("failed"), requests.exceptions.HTTPError("500")):
            question = MagicMock()
            question.answer.side_effect = error
            with self.assertRaises(BatfishAnswerError) as context:
                answer_or_validation_error(question, "snap")
            self.assertIsInstance(context.exception, ValidationError)
            self.assertIs(context.exception.__cause__, error)

    def test_other_errors_propagate(self) -> None:
        question = MagicMock()
        question.answer.side_effect = ValueError("unrelated")
        with self.assertRaises(ValueError):
            answer_or_validation_error(question, "snap")


def test_get_batfish_isis_interface_timers() -> None:
    vi_model = {
        "answerElements": [
            {
                "nodes": {
                    "r1": {
                        "interfaces": {
                            "ge-0/0/0.0": {
                                "isis": {
                                    "level2": {
                                        "cost": 10,
                                        "helloInterval": 9,
                                        "holdTime": 27,
                                        "mode": "ACTIVE",
                                    }
                                }
                            },
                            "ge-0/0/1.0": {
                                "isis": {"level2": {"cost": 10, "mode": "ACTIVE"}}
                            },
                            "ge-0/0/2.0": {},
                        }
                    },
                    "r2": {"interfaces": {"ge-0/0/0.0": {"isis": {"level1": {}}}}},
                }
            }
        ]
    }
    assert get_batfish_isis_interface_timers(vi_model, "R1") == [
        IsisInterfaceLevelTimers(
            node="r1",
            interface="ge-0/0/0.0",
            level=2,
            hello_interval=9,
            hold_time=27,
            mode="ACTIVE",
        ),
        IsisInterfaceLevelTimers(
            node="r1",
            interface="ge-0/0/1.0",
            level=2,
            hello_interval=None,
            hold_time=None,
            mode="ACTIVE",
        ),
    ]
    assert get_batfish_isis_interface_timers(vi_model, "r3") == []


def test_get_batfish_unused_structures() -> None:
    frame = pd.DataFrame(
        [
            {
                "Structure_Type": "route-map",
                "Structure_Name": "UNUSED-RM",
                "Source_Lines": FileLines(
                    filename="configs/r1/show_running-config.txt", lines=[3]
                ),
            },
            {
                "Structure_Type": "route-map",
                "Structure_Name": "OTHER",
                "Source_Lines": FileLines(
                    filename="configs/r2/show_running-config.txt", lines=[3]
                ),
            },
        ]
    )
    assert get_batfish_unused_structures(frame, "r1") == [
        UnusedStructure(struct_type="route-map", struct_name="UNUSED-RM")
    ]


if __name__ == "__main__":
    unittest.main()


def test_get_batfish_igp_adjacencies() -> None:
    def edges(*pairs: tuple[Interface, Interface]) -> pd.DataFrame:
        return pd.DataFrame(pairs, columns=["Interface", "Remote_Interface"])

    r1 = Interface(hostname="r1", interface="GigabitEthernet2")
    r2 = Interface(hostname="r2", interface="GigabitEthernet3")
    interface_properties = TableAnswer(
        {
            "answerElements": [
                {
                    "metadata": {"columnMetadata": []},
                    "rows": [
                        {
                            "Interface": {"hostname": "r1", "interface": r1.interface},
                            "VRF": "red",
                            "All_Prefixes": ["10.0.0.1/24"],
                        },
                        {
                            "Interface": {"hostname": "r2", "interface": r2.interface},
                            "VRF": "blue",
                            "All_Prefixes": ["10.0.0.2/24", "10.1.0.2/24"],
                        },
                    ],
                }
            ]
        }
    )

    assert get_batfish_igp_adjacencies(
        edges((r1, r2), (r2, r1)), edges((r1, r2)), interface_properties, "r1"
    ) == [
        IgpAdjacency(
            protocol=protocol,
            vrf="red",
            interface="GigabitEthernet2",
            neighbor_ips=("10.0.0.2", "10.1.0.2"),
        )
        for protocol in ("OSPF", "EIGRP")
    ]


class TestGetBatfishPrefixLists(unittest.TestCase):
    def test_host_and_ipv6_lines(self) -> None:
        frame = pd.DataFrame(
            [
                {
                    "Node": "r1",
                    "Structure_Type": "Route_Filter_List",
                    "Structure_Name": "MIXED",
                    "Structure_Definition": {
                        "lines": [
                            {"ipWildcard": "192.0.2.0/24", "lengthRange": "24-24"},
                            {"ipWildcard": "192.0.2.1", "lengthRange": "32-32"},
                            {"ipWildcard": "2001:db8:1::/48"},
                        ]
                    },
                },
                {
                    "Node": "r1",
                    "Structure_Type": "Route_Filter_List",
                    "Structure_Name": "EMPTY",
                    "Structure_Definition": {"name": "EMPTY"},
                },
                {
                    "Node": "r2",
                    "Structure_Type": "Route_Filter_List",
                    "Structure_Name": "OTHER",
                    "Structure_Definition": {"lines": []},
                },
            ]
        )
        self.assertEqual(
            get_batfish_prefix_lists(frame, "r1"),
            {
                "MIXED": frozenset({"192.0.2.0/24", "192.0.2.1/32", "2001:db8:1::/48"}),
                "EMPTY": frozenset(),
            },
        )
