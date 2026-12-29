import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class NxosNveVniReplication:
    """One L2 VNI of `show nve vni ingress-replication`.

    ``replication_list`` holds the VTEPs the VNI floods BUM traffic to, with
    the source each was learned from (``CLI`` for a static peer-ip,
    ``BGP-IMET`` for an EVPN Type 3 route). A VNI the device lists with no
    VTEP has an empty list.
    """

    interface: str
    vni: int
    replication_list: dict[str, str]


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class NxosNveVni:
    """One VNI of `show nve vni`.

    ``vni_type`` is ``L2`` or ``L3``. ``bd_or_vrf`` is the VLAN (bridge
    domain) of an L2 VNI, as text, and the VRF of an L3 VNI.
    ``multicast_group`` is the group the VNI floods BUM traffic to, or what
    the device prints in its place (``UnicastBGP`` for ingress replication
    learned from BGP, ``n/a`` for an L3 VNI).
    """

    interface: str
    vni: int
    multicast_group: str
    state: str
    mode: str
    vni_type: str
    bd_or_vrf: str
    flags: str
