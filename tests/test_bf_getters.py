import unittest
from unittest.mock import MagicMock

import pandas as pd
import requests
from pybatfish.datamodel import FileLines
from pybatfish.exception import BatfishException

from lab_tests.bf_getters import (
    BatfishAnswerError,
    answer_or_validation_error,
    get_batfish_bgp_sessions,
    get_batfish_evpn_l3_vnis,
    get_batfish_isis_interface_timers,
    get_batfish_unused_structures,
)
from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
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
