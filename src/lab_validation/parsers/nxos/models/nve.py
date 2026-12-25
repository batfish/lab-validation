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
