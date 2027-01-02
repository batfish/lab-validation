"""Assertions about the warnings Batfish reports on a lab's configs."""

import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import attr

from lab_validation.validators import Vendor
from lab_validation.validators.vendor_validator import ValidationError

# Lines that are right to leave unrecognized in any lab, by vendor, each with its
# reason. A line that matters to one lab only, or that Batfish should learn,
# gets a sickbay entry there instead.
_NO_LOGGING_CONSOLE = {"no logging console": "Console logging is not modeled."}

IGNORED_LINES: Mapping[Vendor, Mapping[str, str]] = {
    Vendor.ARISTA: {
        "no spanning-tree vlan-id 4094": "Spanning tree is not modeled.",
    },
    Vendor.CISCO_IOS: _NO_LOGGING_CONSOLE,
    Vendor.CISCO_IOS_XE: {
        **_NO_LOGGING_CONSOLE,
        "no bgp route-map-cache": "An internal cache of route-map results.",
    },
    Vendor.CISCO_NX: _NO_LOGGING_CONSOLE,
    Vendor.FORTIGATE: {
        "config system settings": "A block header. Each line in it is checked.",
        "set auto-negotiate enable": "Batfish does not wait for traffic to "
        "bring a tunnel up.",
        "set keylifeseconds 1800": "Rekeying is not modeled.",
        "set mode static": "The default, and what Batfish assumes.",
        "set net-device disable": "The default.",
        "set peertype any": "The default.",
        "set role wan": "Used by the GUI.",
        'set schedule "always"': "Batfish applies a policy at all times.",
        "set src-check disable": "Batfish does no reverse path check.",
        "set vdom-type admin": "Names the VDOM that manages the device.",
    },
    Vendor.JUNOS: {
        "set routing-options forwarding-table ecmp-fast-reroute": "Repair on a "
        "link failure is not modeled.",
    },
    Vendor.FRR: {
        "no bgp ebgp-requires-policy": "Batfish never requires a policy on an "
        "eBGP session.",
        "no bgp network import-check": "Batfish originates a network statement "
        "whether or not the main RIB has the prefix.",
    },
}

# A quoted string, a brace, bracket, or semicolon, or a word.
_JUNOS_TOKEN = re.compile(
    r'/\*.*?\*/|#[^\n]*|"(?:\\.|[^"\\])*"|[{}\[\];]|[^\s{}\[\];"]+', re.DOTALL
)
_FORTIOS_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[^\s"]+', re.DOTALL)
_UNESCAPED_QUOTE = re.compile(r'(?<!\\)(?:\\\\)*"')


@attr.s(auto_attribs=True, frozen=True)
class UnrecognizedLine:
    """A line that Batfish reports as unrecognized syntax."""

    text: str
    # The collected file, relative to the lab, and the line numbers in it.
    filename: str
    lines: tuple[int, ...]


def validate_parse_warnings(host: str, spec: dict, details: Sequence[str]) -> None:
    expected = []
    for key, severity in [
        ("expects_fatal_warning", "FATAL:"),
        ("expects_risky_warning", "RISK:"),
    ]:
        for entry in spec.get(key, []):
            if entry["host"] == host:
                expected.append((severity, entry["contains"]))
    for severity, contains in expected:
        if not any(d.startswith(severity) and contains in d for d in details):
            raise ValidationError(
                f"expected {severity} warning containing '{contains}' for '{host}' "
                f"but got: {list(details)}"
            )
    fatal = [d for d in details if d.startswith("FATAL:")]
    if fatal and not any(severity == "FATAL:" for severity, _ in expected):
        raise ValidationError(f"unexpected fatal warning for '{host}': {fatal}")
    if spec.get("strict", False):
        unexpected = [
            d
            for d in details
            if not any(
                d.startswith(severity) and contains in d
                for severity, contains in expected
            )
        ]
        if unexpected or len(details) != len(expected):
            raise ValidationError(
                f"expected {len(expected)} red flag warnings for '{host}', "
                f"got {list(details)}; unexpected: {unexpected}"
            )


def source_configs(lab: Path, host: str) -> list[Path]:
    """Returns the files in the lab's source/configs that are the host's."""
    return sorted(
        f
        for f in (lab / "source" / "configs").glob("*")
        if f.is_file() and f.stem == host
    )


def _collapse(line: str) -> str:
    return " ".join(line.split())


def _unquote(token: str) -> str:
    return token[1:-1] if len(token) > 1 and token[0] == token[-1] == '"' else token


def _quote(line: UnrecognizedLine) -> str:
    return f"'{_collapse(line.text)}'"


def junos_statements(text: str) -> list[list[str]]:
    """Flattens a Junos configuration in braces to the words of each statement."""
    statements: list[list[str]] = []
    path: list[list[str]] = []
    words: list[str] = []

    def emit() -> None:
        if words:
            statements.append([w for level in path for w in level] + words)
            words.clear()

    for match in _JUNOS_TOKEN.finditer(text):
        token = match.group()
        if token.startswith(("/*", "#")) or token in ("[", "]"):
            continue
        if token == "{":
            path.append(list(words))
            words.clear()
        elif token == ";":
            emit()
        elif token == "}":
            emit()
            if path:
                path.pop()
        else:
            words.append(_unquote(token))
    emit()
    return statements


def _in_order(words: Sequence[str], statement: Sequence[str]) -> bool:
    remaining = iter(statement)
    return all(word in remaining for word in words)


@attr.s(auto_attribs=True, frozen=True)
class FortiosStatement:
    """A FortiOS statement and the config and edit lines it is inside."""

    path: tuple[str, ...]
    words: tuple[str, ...]


def fortios_statements(text: str) -> dict[int, FortiosStatement]:
    """Maps line number to the statement that starts there.

    ``end`` and ``next`` are not statements here. A quoted value that spans
    lines belongs to the statement it started in.
    """
    statements: dict[int, FortiosStatement] = {}
    path: list[tuple[str, str]] = []
    for number, logical in _fortios_logical_lines(text):
        words = tuple(_unquote(t) for t in _FORTIOS_TOKEN.findall(logical))
        if not words or words[0].startswith("#"):
            continue
        if words[0] == "next":
            if path and path[-1][0] == "edit":
                path.pop()
        elif words[0] == "end":
            while path and path.pop()[0] != "config":
                pass
        else:
            statements[number] = FortiosStatement(tuple(p for _, p in path), words)
            if words[0] in ("config", "edit"):
                path.append((words[0], " ".join(words)))
    return statements


def _fortios_logical_lines(text: str) -> Iterator[tuple[int, str]]:
    pending: list[str] = []
    start = 0
    quotes = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if not pending:
            start = number
        pending.append(line)
        quotes += len(_UNESCAPED_QUOTE.findall(line))
        if quotes % 2 == 0:
            yield start, "\n".join(pending)
            pending = []
    if pending:
        yield start, "\n".join(pending)


def _authored(
    lab: Path,
    host: str,
    vendor: Vendor,
    unrecognized: Sequence[UnrecognizedLine],
) -> list[tuple[UnrecognizedLine, str]]:
    """Returns the unrecognized lines that are also in the host's source config.

    Each is paired with the text of its failure.
    """
    sources = [f.read_text() for f in source_configs(lab, host)]
    if not sources:
        return []
    ignored = IGNORED_LINES.get(vendor, {})
    found: list[tuple[UnrecognizedLine, str]] = []
    if vendor == Vendor.JUNOS:
        statements = [s for text in sources for s in junos_statements(text)]
        for line in unrecognized:
            words = [_unquote(t) for t in _JUNOS_TOKEN.findall(line.text)]
            if (
                words[:1] == ["set"]
                and _collapse(line.text) not in ignored
                and any(_in_order(words[1:], s) for s in statements)
            ):
                found.append((line, _quote(line)))
    elif vendor == Vendor.FORTIGATE:
        authored = {s for text in sources for s in fortios_statements(text).values()}
        collected: dict[str, dict[int, FortiosStatement]] = {}
        for line in unrecognized:
            if line.filename not in collected:
                collected[line.filename] = fortios_statements(
                    (lab / line.filename).read_text()
                )
            for number in line.lines:
                statement = collected[line.filename].get(number)
                if statement in authored and _collapse(line.text) not in ignored:
                    where = " / ".join(statement.path) or "the top level"
                    found.append((line, f"{_quote(line)} in {where}"))
    else:
        written = {_collapse(l) for text in sources for l in text.split("\n")}
        for line in unrecognized:
            text = _collapse(line.text)
            if text in written and text not in ignored:
                found.append((line, _quote(line)))
    return found


def validate_recognized_lines(
    lab: Path,
    host: str,
    vendor: Vendor,
    spec: dict,
    unrecognized: Sequence[UnrecognizedLine],
) -> None:
    """Assert that Batfish recognizes the config lines that the lab is about.

    Those are the lines in the host's file in ``source/configs/``, except
    IGNORED_LINES, and the lines that contain the text of an
    ``expects_recognized`` entry for the host, which can name a line that the
    device wrote itself. *unrecognized* is every line of the host's collected
    config that Batfish reported unrecognized. Each line is one failure.
    """
    expected = [
        e["contains"] for e in spec.get("expects_recognized", []) if e["host"] == host
    ]
    found = _authored(lab, host, vendor, unrecognized)
    reported = {line for line, _ in found}
    found += [
        (line, _quote(line))
        for line in unrecognized
        if line not in reported and any(c in line.text for c in expected)
    ]
    if not found:
        return
    failures = list(dict.fromkeys(f for _, f in found))
    raise ValidationError(
        "\n".join(
            [
                f"Batfish reports unrecognized syntax for '{host}' on lines the "
                "device accepted:",
                *(f"    {f}" for f in failures),
            ]
        ),
        failures,
    )


# The detail of the parse warning Batfish gives a line it parses but does not
# model.
UNSUPPORTED_DETAIL = "This feature is not currently supported"


def validate_supported_lines(
    host: str, spec: dict, unsupported: Sequence[UnrecognizedLine]
) -> None:
    """Assert that Batfish models the config lines the lab says it must.

    Each ``expects_supported`` entry for the host names, by a ``contains``
    substring, lines that must not get the parse warning UNSUPPORTED_DETAIL.
    *unsupported* is every line of the host's collected config that got it.
    Each such line is one failure.
    """
    expected = [
        e["contains"] for e in spec.get("expects_supported", []) if e["host"] == host
    ]
    found = [line for line in unsupported if any(c in line.text for c in expected)]
    if not found:
        return
    failures = list(dict.fromkeys(_quote(line) for line in found))
    raise ValidationError(
        "\n".join(
            [
                f"Batfish reports '{UNSUPPORTED_DETAIL}' for '{host}' on lines "
                "the device accepted:",
                *(f"    {f}" for f in failures),
            ]
        ),
        failures,
    )
