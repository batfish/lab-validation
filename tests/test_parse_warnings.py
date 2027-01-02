from pathlib import Path

import pytest

from lab_tests.parse_warnings import (
    IGNORED_LINES,
    UnrecognizedLine,
    fortios_statements,
    junos_statements,
    validate_parse_warnings,
    validate_recognized_lines,
    validate_supported_lines,
)
from lab_validation.validators import Vendor
from lab_validation.validators.vendor_validator import ValidationError


@pytest.mark.parametrize("severity", ["fatal", "risky"])
def test_expected_severity(severity):
    prefix = "FATAL:" if severity == "fatal" else "RISK:"
    spec = {
        "strict": True,
        f"expects_{severity}_warning": [{"host": "dut", "contains": "filter-A"}],
    }
    validate_parse_warnings("dut", spec, [f"{prefix} filter-A"])
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", spec, [])
    wrong = "RISK:" if severity == "fatal" else "FATAL:"
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", spec, [f"{wrong} filter-A"])


def test_multiple_warnings_on_one_host():
    spec = {
        "strict": True,
        "expects_risky_warning": [
            {"host": "dut", "contains": "filter-A"},
            {"host": "dut", "contains": "filter-B"},
        ],
    }
    validate_parse_warnings("dut", spec, ["RISK: filter-A", "RISK: filter-B"])
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", spec, ["RISK: filter-A"])


@pytest.mark.parametrize(
    "details",
    [
        ["FATAL: unrelated"],
        ["RISK: unrelated"],
        ["Unrecognized syntax"],
    ],
)
def test_strict_no_warning_control(details):
    validate_parse_warnings("dut", {"strict": True}, [])
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", {"strict": True}, details)


@pytest.mark.parametrize(
    "details",
    [
        ["RISK: unrelated"],
        ["RISK: filter-A", "RISK: unrelated"],
        ["RISK: filter-A", "RISK: filter-A"],
    ],
)
def test_strict_unexpected_warning(details):
    spec = {
        "strict": True,
        "expects_risky_warning": [{"host": "dut", "contains": "filter-A"}],
    }
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", spec, details)


def test_warning_expected_on_other_host_does_not_match():
    spec = {
        "strict": True,
        "expects_risky_warning": [{"host": "other", "contains": "filter-A"}],
    }
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", spec, ["RISK: filter-A"])


def test_default_remains_no_fatal():
    validate_parse_warnings("dut", {}, [])
    validate_parse_warnings("dut", {}, ["RISK: existing"])
    with pytest.raises(ValidationError):
        validate_parse_warnings("dut", {}, ["FATAL: existing"])


def _lab(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def _line(text: str, *lines: int) -> UnrecognizedLine:
    return UnrecognizedLine(text, "configs/dut/show.txt", lines or (1,))


def _failures(
    lab: Path, vendor: Vendor, lines: list[UnrecognizedLine], spec: dict | None = None
) -> list[str]:
    try:
        validate_recognized_lines(lab, "dut", vendor, spec or {}, lines)
    except ValidationError as e:
        return e.failures
    return []


def test_authored_line(tmp_path):
    lab = _lab(tmp_path, {"source/configs/dut.cfg": "router bgp 1\n  bgp  foo\n"})
    lines = [_line("bgp foo"), _line("written by the device"), _line("bgp foo")]
    with pytest.raises(ValidationError) as e:
        validate_recognized_lines(lab, "dut", Vendor.ARISTA, {}, lines)
    assert e.value.failures == ["'bgp foo'"]
    assert "'bgp foo'" in str(e.value)


def test_each_line_is_a_failure(tmp_path):
    lab = _lab(tmp_path, {"source/configs/dut.conf": "one\ntwo\n"})
    lines = [_line("one"), _line("two")]
    assert _failures(lab, Vendor.FRR, lines) == ["'one'", "'two'"]


def test_source_config_of_another_host(tmp_path):
    lab = _lab(tmp_path, {"source/configs/other.cfg": "bgp foo\n"})
    assert _failures(lab, Vendor.ARISTA, [_line("bgp foo")]) == []


def test_expects_recognized(tmp_path):
    spec = {"expects_recognized": [{"host": "dut", "contains": "server 10.0.0.11"}]}
    lines = [_line("server 10.0.0.11"), _line("no aaa root")]
    assert _failures(tmp_path, Vendor.ARISTA, lines, spec) == ["'server 10.0.0.11'"]
    other = {"expects_recognized": [{"host": "other", "contains": "server"}]}
    assert _failures(tmp_path, Vendor.ARISTA, lines, other) == []


def test_expects_recognized_and_authored_line_once(tmp_path):
    config = "config a\n    set b c\nend\n"
    lab = _lab(
        tmp_path,
        {"source/configs/dut.cfg": config, "configs/dut/show.txt": config},
    )
    spec = {"expects_recognized": [{"host": "dut", "contains": "set b"}]}
    assert _failures(lab, Vendor.FORTIGATE, [_line("set b c", 2)], spec) == [
        "'set b c' in config a"
    ]


def test_ignored_line(tmp_path):
    ignored = "no logging console"
    assert ignored in IGNORED_LINES[Vendor.CISCO_NX]
    lab = _lab(tmp_path, {"source/configs/dut.cfg": f"{ignored}\n"})
    assert _failures(lab, Vendor.CISCO_NX, [_line(ignored)]) == []


def test_junos_statements():
    text = """
    /* a comment; with { braces */
    interfaces {
        ge-0/0/0 { # trailing comment
            description "a; b";
            unit 0 { family inet; }
        }
    }
    policy-options { community c members [ 1:1 2:2 ]; }
    """
    assert junos_statements(text) == [
        ["interfaces", "ge-0/0/0", "description", "a; b"],
        ["interfaces", "ge-0/0/0", "unit", "0", "family", "inet"],
        ["policy-options", "community", "c", "members", "1:1", "2:2"],
    ]


@pytest.mark.parametrize(
    "line,authored",
    [
        ("set interfaces ge-0/0/0 unit 101 clear-dont-fragment-bit", True),
        # The device splits one statement into two lines.
        ("set interfaces ge-0/0/0 unit 101 arp 10.0.0.1 publish", True),
        ("set interfaces ge-0/0/0 unit 101 arp 10.0.0.1 mac aa", True),
        ("set interfaces ge-0/0/1 unit 101 clear-dont-fragment-bit", False),
        ("set system services ssh", False),
    ],
)
def test_junos(tmp_path, line, authored):
    config = """
    interfaces {
        ge-0/0/0 {
            unit 101 {
                clear-dont-fragment-bit;
                arp 10.0.0.1 mac aa publish;
            }
        }
    }
    """
    lab = _lab(tmp_path, {"source/configs/dut.cfg": config})
    assert _failures(lab, Vendor.JUNOS, [_line(line)]) == (
        [f"'{line}'"] if authored else []
    )


_FORTIOS = """config firewall policy
    edit 1
        set comments "two
lines; edit 2"
        set schedule "x"
    next
end
config router static
    edit 1
        set vrf 1
    end
"""


def test_fortios_statements():
    statements = fortios_statements(_FORTIOS)
    assert sorted(statements) == [1, 2, 3, 5, 8, 9, 10]
    assert statements[5].path == ("config firewall policy", "edit 1")
    # "end" closes an edit that has no "next".
    assert statements[8].path == ()


def test_fortios_path(tmp_path):
    collected = """config firewall address
    edit 1
        set vrf 1
    next
end
config router static
    edit 1
        set vrf 1
    next
end
"""
    lab = _lab(
        tmp_path,
        {"source/configs/dut.cfg": _FORTIOS, "configs/dut/show.txt": collected},
    )
    lines = [_line("edit 1", 2, 7), _line("set vrf 1", 3, 8), _line("end", 5, 10)]
    assert _failures(lab, Vendor.FORTIGATE, lines) == [
        "'edit 1' in config router static",
        "'set vrf 1' in config router static / edit 1",
    ]


def test_expects_supported():
    spec = {"expects_supported": [{"host": "dut", "contains": "redistribute ospf"}]}
    validate_supported_lines("dut", spec, [_line("neighbor 10.0.0.1 weight 5")])
    with pytest.raises(ValidationError) as e:
        validate_supported_lines(
            "dut", spec, [_line("redistribute ospf 4 metric 40"), _line("other")]
        )
    assert e.value.failures == ["'redistribute ospf 4 metric 40'"]
    validate_supported_lines("other", spec, [_line("redistribute ospf 4 metric 40")])
