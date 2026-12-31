import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class SrosBgpNeighbor:
    """One neighbor from ``info json /state router "Base" bgp neighbor *``.

    ``session_state`` is the SR OS BGP FSM state, e.g. ``Established``.
    """

    peer: str
    session_state: str
