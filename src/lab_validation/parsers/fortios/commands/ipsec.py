"""Parser for FortiOS IPsec command output."""

import re
from collections.abc import Sequence

from lab_validation.parsers.fortios.models.ipsec import FortiosIpsecTunnel

# 'to_peer'  10.0.12.2:0  selectors(total,up): 1/1  rx(pkt,err): 0/0  tx(pkt,err): 0/2
_TUNNEL = re.compile(
    r"'(?P<name>[^']+)'\s+\S+:\d+\s+"
    r"selectors\(total,up\): (?P<total>\d+)/(?P<up>\d+)\s+"
    r"rx\(pkt,err\): \d+/\d+\s+"
    r"tx\(pkt,err\): \d+/\d+"
)


def parse_get_vpn_ipsec_tunnel_summary(text: str) -> Sequence[FortiosIpsecTunnel]:
    """Parses "get vpn ipsec tunnel summary".

    The output is empty on a FortiGate without IPsec tunnels.
    """
    tunnels = []
    for line in text.splitlines():
        if not line.strip():
            continue
        match = _TUNNEL.fullmatch(line.strip())
        assert match is not None, f"Unexpected IPsec tunnel summary line: {line!r}"
        tunnels.append(
            FortiosIpsecTunnel(
                name=match["name"],
                selectors_total=int(match["total"]),
                selectors_up=int(match["up"]),
            )
        )
    return tunnels
