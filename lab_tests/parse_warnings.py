"""Assertions for the red flag warnings declared in parse_warnings.yaml."""

from collections.abc import Sequence

from lab_validation.validators.vendor_validator import ValidationError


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


def validate_recognized_lines(
    host: str, spec: dict, unrecognized: Sequence[str]
) -> None:
    """Assert that Batfish recognizes the config lines declared in parse_warnings.yaml.

    Each ``expects_recognized`` entry names a host and text that a line of its
    configuration contains. The device accepted the line (it is in the collected
    running config), so Batfish must not report it as unrecognized syntax.
    *unrecognized* is the text of each line Batfish reported unrecognized for the host.
    """
    flagged = [
        line
        for entry in spec.get("expects_recognized", [])
        if entry["host"] == host
        for line in unrecognized
        if entry["contains"] in line
    ]
    if flagged:
        raise ValidationError(
            f"Batfish reports unrecognized syntax for '{host}' on lines the device "
            f"accepted: {flagged}"
        )
