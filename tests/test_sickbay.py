import unittest

import pytest

from lab_tests.sickbay import (
    Sickbay,
    SickbayEntry,
    Skip,
    SkipType,
    check_expected_failures,
)


class TestSickbayEntry(unittest.TestCase):
    def test_matches_with_hostname(self) -> None:
        entry = SickbayEntry(test_name="test_stuff", hostname="a.*")
        self.assertFalse(entry.matches("test_stuffs", None))
        self.assertFalse(entry.matches("test_stuffs", "a"))
        self.assertFalse(entry.matches("test_stuff", None))
        self.assertTrue(entry.matches("test_stuff", "a"))
        self.assertTrue(entry.matches("test_stuff", "abc"))
        self.assertFalse(entry.matches("test_stuff", "ba"))
        self.assertFalse(entry.matches("test_stuff", "bab"))
        # check that regex match must be full
        entry = SickbayEntry(test_name="test_stuff", hostname="a")
        self.assertFalse(entry.matches("test_stuff", "aaaaa"))

    def test_matches_without_hostname(self) -> None:
        entry = SickbayEntry(test_name="test_stuff", hostname=None)
        self.assertFalse(entry.matches("test_stuffs", None))
        self.assertTrue(entry.matches("test_stuff", None))
        self.assertTrue(entry.matches("test_stuff", "a"))


class TestSickbay(unittest.TestCase):
    def test_from_dict_reads_failures(self) -> None:
        sickbay = Sickbay.from_dict(
            {"entries": [{"test_name": "t", "failures": ["a", "b"]}]}
        )
        self.assertEqual(sickbay.entries[0].failures, ("a", "b"))

    def test_from_dict_rejects_invalid_entries(self) -> None:
        for extra in [
            {"failure": ["a"]},
            {"failures": []},
            {"failures": [""]},
            {"failures": "a"},
            {"skip": {"raeson": "r"}},
            {"failures": ["a"], "skip": {"skip_type": "dont_run"}},
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Sickbay.from_dict({"entries": [{"test_name": "t", **extra}]})

    def test_matches_returns_every_entry(self) -> None:
        first = SickbayEntry(test_name="t", hostname="a|b", failures=("x",))
        second = SickbayEntry(test_name="t", hostname="a", failures=("y",))
        sickbay = Sickbay(entries=[first, second])
        self.assertEqual(sickbay.matches("t", "a"), [first, second])
        self.assertEqual(sickbay.matches("t", "b"), [first])
        self.assertEqual(sickbay.matches("t", "c"), [])

    def test_matches_rejects_an_entry_without_failures_beside_another(self) -> None:
        sickbay = Sickbay(
            entries=[
                SickbayEntry(test_name="t", hostname="a", failures=("x",)),
                SickbayEntry(test_name="t", hostname="a|b"),
            ]
        )
        with pytest.raises(ValueError, match="each of them needs failures"):
            sickbay.matches("t", "a")
        self.assertEqual(len(sickbay.matches("t", "b")), 1)


def _entry(reason: str, *failures: str) -> SickbayEntry:
    skip = Skip(skip_type=SkipType.XFAIL, reason=reason)
    return SickbayEntry(test_name="t", hostname=None, skip=skip, failures=failures)


def test_check_expected_failures_all_expected() -> None:
    entries = [_entry("one", "10.1.1.0/24"), _entry("two", "Device only:")]
    failures = ["Batfish only: 10.1.1.0/24", "Device only: x", "Device only: y"]
    assert check_expected_failures(entries, failures) is None


def test_check_expected_failures_reports_both_differences() -> None:
    entries = [_entry("one", "a'"), _entry("two", "gone")]
    message = check_expected_failures(entries, ["a' differs", "new difference"])
    assert message is not None
    assert message.splitlines()[1:] == [
        "Failures that were not expected:",
        "new difference",
        "Texts that matched no failure:",
        "'gone' (reason: two)",
    ]


def test_check_expected_failures_text_does_not_span_failures() -> None:
    assert check_expected_failures([_entry("one", "a\nb")], ["a", "b"]) is not None


if __name__ == "__main__":
    unittest.main()
