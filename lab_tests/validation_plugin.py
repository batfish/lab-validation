"""Pytest plugin that implements custom test generation for lab validation."""

from collections.abc import Generator, Sequence

import pytest
from _pytest.mark import ParameterSet
from pytest import MarkDecorator

from lab_validation.validators import Vendor
from lab_validation.validators.vendor_validator import ValidationError

from .lab_getters import SNAPSHOT_PATH, get_host_nos, get_sickbay
from .sickbay import Sickbay, SickbayEntry, SkipType, check_expected_failures
from .test_labs import LAB_NAME_CONFIG_OPTION


def pytest_addoption(parser):
    """Add custom command line options to pytest. Enables us to specify a lab by name.

    See https://docs.pytest.org/en/5.4.2/reference.html#_pytest.hookspec.pytest_addoption
    """
    parser.addoption(
        f"--{LAB_NAME_CONFIG_OPTION}",
        help="The name of the lab to validate",
    )


def get_params(
    host_nos: Sequence[tuple[str, Vendor]], sickbay: Sickbay, test_name: str
) -> list[ParameterSet]:
    """Returns the parameterization of the given test name.

    Marks parameters for sickbayed tests as xfail, so that we see when they turn green.
    """
    return [
        pytest.param(
            hostname,
            vendor,
            marks=get_sickbay_marks(sickbay.matches(test_name, hostname)),
        )
        for hostname, vendor in host_nos
    ]


def get_sickbay_marks(entries: Sequence[SickbayEntry]) -> list[MarkDecorator]:
    """Returns the marks for a test that the given sickbay entries match."""
    if not entries:
        return []
    marks = [get_xfail_mark(entries)]
    if entries[0].failures is not None:
        # Read by the setup and call hooks.
        marks.append(pytest.mark.sickbay_failures(tuple(entries)))
    return marks


def get_xfail_mark(entries: Sequence[SickbayEntry]) -> MarkDecorator:
    reasons = dict.fromkeys(e.skip.reason for e in entries if e.skip.reason is not None)
    return pytest.mark.xfail(
        reason="; ".join(reasons) or "This test is sickbayed",
        run=all(e.skip.skip_type != SkipType.DONT_RUN for e in entries),
        strict=True,
        raises=ValidationError,
    )


def _run_expecting_failures(item: pytest.Item) -> Generator[None, object, object]:
    """Fails a test whose failures are not the ones its sickbay entries list.

    A ValidationError that matches them is re-raised, for the xfail mark.
    """
    try:
        return (yield)
    except ValidationError as e:
        mark = item.get_closest_marker("sickbay_failures")
        if mark is None or item.config.getoption("runxfail"):
            raise
        mismatch = check_expected_failures(mark.args[0], e.failures)
        if mismatch is None:
            raise
    # Outside the except block, so that the report does not repeat the whole
    # ValidationError ahead of the differences.
    pytest.fail(mismatch, pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Generator[None, object, object]:
    # A fixture can raise BatfishAnswerError, a ValidationError.
    return (yield from _run_expecting_failures(item))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, object]:
    return (yield from _run_expecting_failures(item))


def pytest_generate_tests(metafunc):
    """This hook controls test generation and parameterization

    See https://docs.pytest.org/en/5.4.2/parametrize.html#pytest-generate-tests
    and https://docs.pytest.org/en/5.4.2/reference.html#_pytest.python.Metafunc
    """
    lab_name: str = metafunc.config.getoption(LAB_NAME_CONFIG_OPTION)
    if not SNAPSHOT_PATH.joinpath(lab_name).is_dir():
        raise Exception(f"snapshot '{lab_name}' is not available")
    host_nos = get_host_nos(lab_name)
    sickbay = get_sickbay(lab_name)
    func_name = metafunc.function.__name__

    # parametrize tests that require per-host validation
    if "hostname" in metafunc.fixturenames:
        metafunc.parametrize(
            "hostname,vendor",
            get_params(host_nos, sickbay, func_name),
        )


def pytest_collection_modifyitems(config, items):
    """Look at all collected tests and sickbay as needed. This applies to all not-already-parametrized tests"""
    lab_name: str = config.getoption(LAB_NAME_CONFIG_OPTION)
    sickbay = get_sickbay(lab_name)

    for item in items:
        # If this item hasn't already been marked as xfail in parameterization step
        if not list(item.iter_markers(name="xfail")):
            # if matches the sickbay
            for mark in get_sickbay_marks(sickbay.matches(item.name, None)):
                item.add_marker(mark)
