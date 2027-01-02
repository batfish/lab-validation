import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class FrrEvpnVni:
    """One VNI in 'show evpn vni json'.

    ``vni_type`` is "L2" or "L3". ``vxlan_interface`` is None for an L3 VNI
    that has no VXLAN device. ``remote_vteps`` is the flood list of an L2 VNI,
    and is empty for an L3 VNI.
    """

    vni: int
    vni_type: str
    vxlan_interface: str | None
    tenant_vrf: str
    remote_vteps: frozenset[str]
