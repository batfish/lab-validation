"""Parser for IOS / IOS-XE "show ip local policy"."""

import re

# First line of the output when a route-map is applied to the traffic the
# router originates itself ("ip local policy route-map <name>"), e.g.
#   Local policy routing is enabled, using route map PBR-LOCAL
# With no local policy it is "Local policy routing is disabled".
_ENABLED = re.compile(r"^Local policy routing is enabled, using route map (\S+)")


def parse_show_ip_local_policy(text: str) -> str | None:
    """The route-map "show ip local policy" says local policy routing uses,
    or None when local policy routing is disabled."""
    for line in text.splitlines():
        m = _ENABLED.match(line.strip())
        if m:
            return m.group(1)
    return None
