import pytest

from lab_tests.sickbay import Sickbay
from lab_tests.validation_plugin import get_params
from lab_validation.validators import Vendor

pytest_plugins = ["pytester"]

TWO_ENTRIES = [
    {"test_name": "test_x", "failures": ["first"], "skip": {"reason": "issue-1"}},
    {"test_name": "test_x", "failures": ["second"], "skip": {"reason": "issue-2"}},
]


def test_get_params_joins_the_reasons_of_every_entry() -> None:
    sickbay = Sickbay.from_dict({"entries": TWO_ENTRIES})
    [param] = get_params([("nx1", Vendor.CISCO_NX)], sickbay, "test_x")
    xfail, failures = param.marks
    assert xfail.kwargs["reason"] == "issue-1; issue-2"
    assert failures.args == (tuple(sickbay.entries),)


def test_get_params_without_an_entry_has_no_marks() -> None:
    [param] = get_params([("nx1", Vendor.CISCO_NX)], Sickbay(entries=[]), "test_x")
    assert not param.marks


def _run(pytester: pytest.Pytester, body: str, *args: str) -> pytest.RunResult:
    """Runs a test_x marked as the plugin marks it for TWO_ENTRIES."""
    pytester.makeini("[pytest]\nmarkers = sickbay_failures: entries\n")
    pytester.makeconftest(
        "from lab_tests.validation_plugin import (\n"
        "    pytest_runtest_call,\n"
        "    pytest_runtest_setup,\n"
        ")\n"
    )
    pytester.makepyfile(f"""
import pytest

from lab_tests.sickbay import Sickbay
from lab_tests.validation_plugin import get_sickbay_marks
from lab_validation.validators.utils.validation_utils import check_failures

SICKBAY = Sickbay.from_dict({{"entries": {TWO_ENTRIES!r}}})


def marked(f):
    for mark in get_sickbay_marks(SICKBAY.matches("test_x", None)):
        f = mark(f)
    return f


{body}
""")
    return pytester.runpytest(*args)


def _failing_test(*failures: str) -> str:
    found = dict.fromkeys(failures, "")
    return f"""
@marked
def test_x():
    check_failures({found!r})
"""


def test_expected_failures_xfail(pytester: pytest.Pytester) -> None:
    _run(pytester, _failing_test("first", "second")).assert_outcomes(xfailed=1)


def test_unexpected_failure_fails(pytester: pytest.Pytester) -> None:
    result = _run(pytester, _failing_test("first", "second", "third"))
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["Failures that were not expected:", "third"])
    result.stdout.no_fnmatch_line("*ValidationError*")


def test_fixed_issue_fails(pytester: pytest.Pytester) -> None:
    result = _run(pytester, _failing_test("first"))
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["'second' (reason: issue-2)"])


def test_no_failures_is_a_strict_xpass(pytester: pytest.Pytester) -> None:
    result = _run(pytester, _failing_test())
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*XPASS(strict)*"])


def test_runxfail_shows_the_failures(pytester: pytest.Pytester) -> None:
    result = _run(pytester, _failing_test("third"), "--runxfail")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*ValidationError: third"])


@pytest.mark.parametrize(
    "message,outcome", [("first second", "xfailed"), ("third", "errors")]
)
def test_failures_of_a_fixture(
    pytester: pytest.Pytester, message: str, outcome: str
) -> None:
    body = f"""
from lab_validation.validators.vendor_validator import ValidationError


@pytest.fixture
def answer():
    raise ValidationError({message!r})


@marked
def test_x(answer):
    pass
"""
    _run(pytester, body).assert_outcomes(**{outcome: 1})
