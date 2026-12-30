import re
from collections.abc import Sequence
from enum import Enum
from typing import Any, ClassVar

import attr
from cerberus import Validator


class SkipType(Enum):
    """Different ways of skipping a test."""

    XFAIL = "xfail"
    DONT_RUN = "dont_run"

    @staticmethod
    def of(value: str) -> "SkipType":
        return SkipType[value.upper()]


@attr.s(auto_attribs=True, kw_only=True, frozen=True)
class Skip:
    """Details about how and why the test should be skipped."""

    SCHEMA: ClassVar = {
        "skip_type": {"type": "string", "allowed": [e.value for e in SkipType]},
        "reason": {"type": "string"},
    }

    # By default, run the test and XFAIL, give no reason.
    skip_type: SkipType = attr.ib(default=SkipType.XFAIL)
    reason: str | None = attr.ib(default=None)

    @classmethod
    def from_dict(cls, d: dict[str, str]) -> "Skip":
        st = d.get("skip_type")
        return Skip(
            skip_type=SkipType.XFAIL if st is None else SkipType.of(st),
            reason=d.get("reason"),
        )


@attr.s(auto_attribs=True, kw_only=True, frozen=True)
class SickbayEntry:
    """A single entry in the lab Sickbay"""

    SCHEMA: ClassVar = {
        # For now require both match conditions to make code simpler. Can be relaxed later.
        "test_name": {"type": "string", "required": True},
        "hostname": {"type": "string"},
        "skip": {"type": "dict", "schema": Skip.SCHEMA},
        # An empty string would be a substring of every failure.
        "failures": {
            "type": "list",
            "empty": False,
            "schema": {"type": "string", "empty": False},
        },
    }

    test_name: str
    hostname: str | None
    skip: Skip = attr.ib(factory=Skip)
    # Substrings of the failures the test is expected to have. Without them,
    # any ValidationError is expected.
    failures: tuple[str, ...] | None = attr.ib(default=None)

    def __attrs_post_init__(self) -> None:
        if self.failures is not None and self.skip.skip_type == SkipType.DONT_RUN:
            raise ValueError(
                f"Sickbay entry for {self.test_name} has failures and skip_type "
                "dont_run, but a test that does not run has no failures"
            )

    def matches(self, test_name: str, hostname: str | None) -> bool:
        if test_name is None and hostname is None:
            raise ValueError("Invalid criteria to match sickbay entry")
        return test_name == self.test_name and (
            self.hostname is None
            or (hostname is not None and bool(re.fullmatch(self.hostname, hostname)))
        )

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SickbayEntry":
        skip = d.get("skip")
        failures = d.get("failures")
        return SickbayEntry(
            test_name=d["test_name"],
            hostname=d.get("hostname"),
            skip=Skip.from_dict(skip) if skip is not None else Skip(),
            failures=tuple(failures) if failures is not None else None,
        )


@attr.s(auto_attribs=True, kw_only=True, frozen=True)
class Sickbay:
    """Represents a set of sickbayed tests for a single lab."""

    SCHEMA: ClassVar = {
        "entries": {
            "type": "list",
            "schema": {"type": "dict", "schema": SickbayEntry.SCHEMA},
        },
    }

    entries: list[SickbayEntry]

    def matches(self, test_name: str, hostname: str | None) -> list[SickbayEntry]:
        """Returns the matching sickbay entries.

        Several entries may match only if each lists its failures.
        """
        found = [e for e in self.entries if e.matches(test_name, hostname)]
        if len(found) > 1 and any(e.failures is None for e in found):
            raise ValueError(
                f"Several sickbay entries match {test_name} on {hostname}, so "
                "each of them needs failures"
            )
        return found

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Sickbay":
        cls._validate_data(d)
        return Sickbay(
            entries=[SickbayEntry.from_dict(e) for e in d.get("entries", [])]
        )

    @classmethod
    def _validate_data(cls, d: dict[str, Any]) -> None:
        v = Validator()
        if not v.validate(d, cls.SCHEMA):
            raise ValueError(f"Invalid sickbay: {v.errors}")


def check_expected_failures(
    entries: Sequence[SickbayEntry], failures: Sequence[str]
) -> str | None:
    """Compares a test's failures with the texts its sickbay entries list.

    Returns None if every failure contains a listed text and every listed text
    is in some failure, and otherwise a description of the differences.
    """
    expected = [(text, e.skip.reason) for e in entries for text in e.failures or ()]
    unexpected = [f for f in failures if not any(t in f for t, _ in expected)]
    unmatched = [
        (text, reason)
        for text, reason in expected
        if not any(text in f for f in failures)
    ]
    if not unexpected and not unmatched:
        return None
    lines = ["The test's failures differ from those its sickbay entries list."]
    if unexpected:
        lines.append("Failures that were not expected:")
        lines.extend(unexpected)
    if unmatched:
        lines.append("Texts that matched no failure:")
        lines.extend(f"{text!r} (reason: {reason})" for text, reason in unmatched)
    return "\n".join(lines)
