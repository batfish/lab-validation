import tempfile
import unittest
from pathlib import Path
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


_REQUEUE = BatfishException(
    "Work finished with status WorkStatusCode.REQUEUEFAILURE\nwork_item: {}"
)
_DATAPLANING_FAIL = requests.exceptions.HTTPError(
    "500 Server Error: ... Failed to queue work: Cannot queue dataplane dependent "
    "work for 5312: Status is DATAPLANING_FAIL but no incomplete dataplaning work exists"
)
# The end of a work log, in Java's format for a stack trace.
_LOG = (
    "Loading configurations for NetworkSnapshot{network=780e, snapshot=5312}\n"
    "Exception in container:780e, testrig:5312; exception:"
    "org.batfish.common.BatfishException: Failed to compute the data plane\n"
    "\tat org.batfish.main.Batfish.computeDataPlane(Batfish.java:724)\n"
    "\tSuppressed: java.lang.IllegalStateException: suppressed\n"
    "\t\tat org.batfish.Other.run(Other.java:1)\n"
    "\tCaused by: java.lang.IllegalStateException: cause of the suppressed\n"
    "Caused by: java.util.regex.PatternSyntaxException: Illegal repetition near index 1\n"
    "{\n"
    "\tat java.base/java.util.regex.Pattern.error(Pattern.java:2205)\n"
    "\t... 2 more\n"
    '{"answerElements":[{"answer":["Caused by: in the JSON"]}],"status":"FAILURE"}'
)
_EXCEPTION = (
    "The data plane failed with: "
    "org.batfish.common.BatfishException: Failed to compute the data plane\n"
    "Caused by: java.util.regex.PatternSyntaxException: Illegal repetition near index 1\n"
    "{"
)


def _terminated_abnormally(log: str, msg: str = "") -> BatfishException:
    """The error pybatfish raises for work that crashed."""
    return BatfishException(
        f"Work terminated abnormally\nwork_item: {{}}\n\n{msg}log: {log}"
    )


def _failed_question(error: Exception) -> MagicMock:
    question = MagicMock()
    question.get_name.return_value = "routes"
    question.answer.side_effect = error
    return question


def _answer_error(bf: MagicMock, error: Exception, snapshot: str = "snap") -> str:
    """The message of the BatfishAnswerError for a question failing with error."""
    try:
        answer_or_validation_error(_failed_question(error), snapshot, bf)
    except BatfishAnswerError as e:
        return str(e)
    raise AssertionError("no BatfishAnswerError")


class TestAnswerOrValidationError(unittest.TestCase):
    def test_returns_the_answer(self) -> None:
        question = MagicMock()
        self.assertIs(
            answer_or_validation_error(question, "snap", MagicMock()),
            question.answer.return_value,
        )
        question.answer.assert_called_once_with(snapshot="snap")

    def test_batfish_failures_are_validation_errors(self) -> None:
        bf = MagicMock()
        for error in (BatfishException("failed"), requests.exceptions.HTTPError("500")):
            with self.assertRaises(BatfishAnswerError) as context:
                answer_or_validation_error(_failed_question(error), "snap", bf)
            self.assertIsInstance(context.exception, ValidationError)
            self.assertIs(context.exception.__cause__, error)
            self.assertEqual(
                str(context.exception),
                f"Batfish failed to answer routes on snapshot snap: {error}",
            )
        bf.generate_dataplane.assert_not_called()

    def test_other_errors_propagate(self) -> None:
        with self.assertRaises(ValueError):
            answer_or_validation_error(
                _failed_question(ValueError("unrelated")), "snap", MagicMock()
            )

    def test_dataplane_failures_have_the_exception(self) -> None:
        bf = MagicMock()
        bf.generate_dataplane.side_effect = _terminated_abnormally(_LOG)
        for error in (_REQUEUE, _DATAPLANING_FAIL):
            self.assertEqual(
                _answer_error(bf, error),
                f"Batfish failed to answer routes on snapshot snap: {error}\n"
                f"{_EXCEPTION}",
            )
        bf.generate_dataplane.assert_called_once_with("snap")

    def test_each_snapshot_and_session_has_its_own_run(self) -> None:
        bf, other_bf = MagicMock(), MagicMock()
        _answer_error(bf, _REQUEUE)
        _answer_error(bf, _REQUEUE, "other")
        _answer_error(other_bf, _REQUEUE)
        self.assertEqual(bf.generate_dataplane.call_count, 2)
        other_bf.generate_dataplane.assert_called_once_with("snap")

    def test_truncated_log_is_read_from_its_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "log"
            log_file.write_text(_LOG)
            bf = MagicMock()
            bf.generate_dataplane.side_effect = _terminated_abnormally(
                "...\tat the.end.of.Trace(Trace.java:1)",
                f"Full log written to {log_file}\n",
            )
            self.assertTrue(_answer_error(bf, _REQUEUE).endswith(_EXCEPTION))

    def test_exception_without_a_stack_trace(self) -> None:
        bf = MagicMock()
        bf.generate_dataplane.side_effect = _terminated_abnormally(
            "Exception in container:780e, testrig:5312; exception:FATAL ERROR: no"
            '{"answerElements":[]}'
        )
        self.assertTrue(
            _answer_error(bf, _REQUEUE).endswith(
                "\nThe data plane failed with: FATAL ERROR: no"
            )
        )

    def test_second_run_that_succeeds(self) -> None:
        bf = MagicMock()
        self.assertEqual(
            _answer_error(bf, _REQUEUE),
            f"Batfish failed to answer routes on snapshot snap: {_REQUEUE}\n"
            "Computing the data plane again to find the exception succeeded.",
        )

    def test_second_run_without_an_exception_in_its_log(self) -> None:
        for error, first_line in (
            (_terminated_abnormally("Loading\n"), "Work terminated abnormally"),
            (_REQUEUE, "Work finished with status WorkStatusCode.REQUEUEFAILURE"),
            (requests.exceptions.ConnectionError("refused"), "refused"),
        ):
            bf = MagicMock()
            bf.generate_dataplane.side_effect = error
            self.assertEqual(
                _answer_error(bf, _DATAPLANING_FAIL),
                "Batfish failed to answer routes on snapshot snap: "
                f"{_DATAPLANING_FAIL}\n"
                "Computing the data plane again to find the exception failed "
                f"without one in its log: {first_line}",
            )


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


def test_get_batfish_igp_adjacencies_unnumbered_neighbor() -> None:
    """The borrowed address is in Primary_Address only."""
    r1 = Interface(hostname="r1", interface="Ethernet1")
    r2 = Interface(hostname="r2", interface="Ethernet2")
    interface_properties = TableAnswer(
        {
            "answerElements": [
                {
                    "metadata": {"columnMetadata": []},
                    "rows": [
                        {
                            "Interface": {
                                "hostname": i.hostname,
                                "interface": i.interface,
                            },
                            "VRF": "default",
                            "All_Prefixes": [],
                            "Primary_Address": f"unnumbered:Loopback0:{ip}",
                        }
                        for i, ip in ((r1, "10.0.0.1"), (r2, "10.0.0.2"))
                    ],
                }
            ]
        }
    )

    assert get_batfish_igp_adjacencies(
        pd.DataFrame([(r1, r2)], columns=["Interface", "Remote_Interface"]),
        pd.DataFrame(columns=["Interface", "Remote_Interface"]),
        interface_properties,
        "r1",
    ) == [
        IgpAdjacency(
            protocol="OSPF",
            vrf="default",
            interface="Ethernet1",
            neighbor_ips=("10.0.0.2",),
        )
    ]
