import re
from collections.abc import Mapping, Sequence

from .utils import to_interface_name

# A port row of `show spanning-tree`, e.g.
#   Eth1/1           Desg FWD 4         224.1    Edge P2p
#   Eth1/3           Desg BKN*4         128.3    Network P2p *BA_Inc
# The state can run into the cost when it is flagged with '*'.
_PORT_ROW = re.compile(
    r"^(?P<name>\S+)\s+(?P<role>\S+)\s+(?P<sts>[A-Z]+\*?)\s*(?P<cost>\d+)\s+"
    r"(?P<prio>\d+\.\d+)\s+(?P<type>.*?)\s*$"
)


def parse_show_spanning_tree_types(text: str) -> Mapping[str, Sequence[str]]:
    """Map each port in `show spanning-tree` to its Type column, once per
    VLAN the port is in, e.g. `Edge P2p` or `Network P2p *BA_Inc`.

    A device that runs no spanning tree prints no port rows; that yields an
    empty mapping.
    """
    types: dict[str, list[str]] = {}
    in_table = False
    for line in text.splitlines():
        if line.startswith("Interface") and line.split()[-1] == "Type":
            in_table = True
            continue
        if not in_table or line.startswith("----"):
            continue
        if not line.strip():
            in_table = False
            continue
        m = _PORT_ROW.match(line)
        if m is None:
            raise ValueError(f"Unrecognized show spanning-tree row: {line!r}")
        name = to_interface_name(m.group("name"))
        types.setdefault(name, []).append(" ".join(m.group("type").split()))
    return types


def parse_show_spanning_tree(text: str) -> Mapping[str, bool]:
    """Map each port in `show spanning-tree` to whether NX-OS runs it as an
    edge port.

    The Type column of a port's row names `Edge` for an edge port, whether
    it is one by `spanning-tree port type edge` or by `port type edge trunk`.
    A port in several VLANs (on a trunk) is edge if any VLAN says so.
    """
    return {
        name: any("Edge" in t.split() for t in port_types)
        for name, port_types in parse_show_spanning_tree_types(text).items()
    }
