import ipaddress
import re
from collections.abc import Mapping

# A prefix-list at the top of `show configuration policy-options`.
_PREFIX_LIST = re.compile(r"^prefix-list\s+(\S+)\s*\{\s*$")
# An entry, written in the list (`192.0.2.0/24;`) or, under `display
# inheritance`, in the comment that gives what an apply-path expanded to
# (`##     2001:db8::1/128; `). The device writes a host without a length when
# the configuration does.
_ENTRY = re.compile(r"^(?:##\s+)?([0-9A-Fa-f.:]+(?:/\d+)?);\s*$")


def normalize_prefix(text: str) -> str:
    """A prefix as ipaddress writes it, with a length for a host address."""
    return str(ipaddress.ip_network(text.strip(), strict=False))


def parse_show_configuration_policy_options_inheritance(
    text: str,
) -> Mapping[str, frozenset[str]]:
    """Each prefix-list of the main configuration and the prefixes it holds,
    from `show configuration policy-options | display inheritance`.

    The prefixes are the list's own entries and, for an `apply-path`, the
    ones the device says it expanded to, IPv4 and IPv6 alike. Prefix-lists
    of logical systems are not in this output.
    """
    lists: dict[str, set[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if current is None:
            match = _PREFIX_LIST.match(raw.rstrip())
            if match:
                current = match.group(1)
                lists[current] = set()
            continue
        if line == "}":
            current = None
            continue
        entry = _ENTRY.match(line)
        if entry:
            try:
                lists[current].add(normalize_prefix(entry.group(1)))
            except ValueError:
                # Not an address, such as a "##" line of other text.
                continue
    return {name: frozenset(prefixes) for name, prefixes in lists.items()}
