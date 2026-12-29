import unittest
from unittest.mock import MagicMock

import requests
from pybatfish.exception import BatfishException

from lab_tests.bf_getters import (
    BatfishAnswerError,
    answer_or_validation_error,
    get_batfish_isis_interface_timers,
)
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.vendor_validator import ValidationError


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


if __name__ == "__main__":
    unittest.main()
