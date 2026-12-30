"""VXLAN VNI data model (Batfish vxlanVniProperties)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class VxlanVniProperties:
    """One row of Batfish's vxlanVniProperties (an L2 VNI on a node).

    ``vtep_flood_list`` is the set of VTEPs Batfish floods BUM traffic to with
    unicast (ingress) replication; it is None when the VNI uses a multicast
    group instead.
    """

    node: str
    vrf: str
    vni: int
    vlan: int | None
    local_vtep_ip: str | None
    multicast_group: str | None
    vtep_flood_list: frozenset[str] | None


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class EvpnL3Vni:
    """One row of Batfish's evpnL3VniProperties (an L3 VNI on a node)."""

    node: str
    vrf: str
    vni: int
