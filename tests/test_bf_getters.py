import unittest
from unittest.mock import MagicMock

import requests
from pybatfish.exception import BatfishException

from lab_tests.bf_getters import BatfishAnswerError, answer_or_validation_error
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


if __name__ == "__main__":
    unittest.main()
