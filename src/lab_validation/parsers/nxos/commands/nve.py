"""Parsers for NX-OS `show nve vni` and `show nve vni ingress-replication`."""

import re

from lab_validation.parsers.nxos.models.nve import NxosNveVni, NxosNveVniReplication

_HEADER_RE = re.compile(r"^Interface\s+VNI\s+Replication List\s+Source")
# "nve1      5010     2.2.2.2           BGP-IMET 00:00:27" or "nve1      5010"
_VNI_RE = re.compile(r"^(nve\d+)\s+(\d+)(?:\s+(\d+\.\d+\.\d+\.\d+)\s+(\S+))?")
# A further VTEP of the VNI above: "                   3.3.3.3   CLI  00:00:27"
_PEER_RE = re.compile(r"^\s+(\d+\.\d+\.\d+\.\d+)\s+(\S+)")


def parse_show_nve_vni_ingress_replication(
    text: str,
) -> list[NxosNveVniReplication] | None:
    """Parses `show nve vni ingress-replication`.

    Returns None when the output has no table (e.g. the command is rejected
    because `feature nv overlay` is not enabled).
    """
    lines = text.splitlines()
    if not any(_HEADER_RE.match(line) for line in lines):
        return None
    vnis: list[tuple[str, int, dict[str, str]]] = []
    for line in lines:
        m = _VNI_RE.match(line)
        if m:
            peers: dict[str, str] = {}
            if m.group(3):
                peers[m.group(3)] = m.group(4)
            vnis.append((m.group(1), int(m.group(2)), peers))
            continue
        m = _PEER_RE.match(line)
        if m and vnis:
            vnis[-1][2][m.group(1)] = m.group(2)
    return [
        NxosNveVniReplication(interface=i, vni=v, replication_list=p)
        for i, v, p in vnis
    ]


_NVE_VNI_HEADER_RE = re.compile(
    r"^Interface\s+VNI\s+Multicast-group\s+State\s+Mode\s+Type\s+\[BD/VRF\]"
)
# "nve1      10010    239.1.1.10        Up    CP   L2 [10]      SA"
_NVE_VNI_RE = re.compile(
    r"^(nve\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(L2|L3)\s+\[([^\]]*)\]\s*(.*?)\s*$"
)


def parse_show_nve_vni(text: str) -> list[NxosNveVni] | None:
    """Parses `show nve vni`.

    Returns None when the output has no table (e.g. the command is rejected
    because `feature nv overlay` is not enabled).
    """
    lines = text.splitlines()
    if not any(_NVE_VNI_HEADER_RE.match(line) for line in lines):
        return None
    vnis = []
    for line in lines:
        m = _NVE_VNI_RE.match(line)
        if not m:
            continue
        vnis.append(
            NxosNveVni(
                interface=m.group(1),
                vni=int(m.group(2)),
                multicast_group=m.group(3),
                state=m.group(4),
                mode=m.group(5),
                vni_type=m.group(6),
                bd_or_vrf=m.group(7),
                flags=m.group(8),
            )
        )
    return vnis
