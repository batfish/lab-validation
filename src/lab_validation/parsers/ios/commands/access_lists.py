"""Parser for IOS / IOS-XE "show ip access-lists"."""

import re

# Header of each IPv4 access list the device has, whether the running
# configuration defines it or the software does on its own, e.g.
#   Standard IP access list 10
#   Extended IP access list meraki-fqdn-dns
#   Reflexive IP access list MIRROR
# The name may be followed by a qualifier such as "(per-user)".
_HEADER = re.compile(
    r"^(?:Standard|Extended|Reflexive|Role-based|Dynamic) IP access list (\S+)"
)


def parse_show_ip_access_lists(text: str) -> set[str]:
    """Names of the IPv4 access lists "show ip access-lists" lists."""
    names = set()
    for line in text.splitlines():
        m = _HEADER.match(line)
        if m:
            names.add(m.group(1))
    return names
