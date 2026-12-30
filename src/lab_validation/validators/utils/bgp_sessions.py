"""Comparison of the BGP sessions of a device with Batfish's."""

from collections.abc import Sequence
from ipaddress import AddressValueError, IPv4Address
from typing import Any

from lab_validation.validators.batfish_models.bgp_session import BgpSessionState


def compare_bgp_sessions(
    device: Sequence[BgpSessionState], batfish: Sequence[BgpSessionState]
) -> dict[Any, Any]:
    """Fails each session that is established on one side only.

    Sessions are matched by VRF and peer address. A session that neither side
    has established passes, whether or not both list it. Only IPv4 peer
    addresses are compared: IPv6 peers and Batfish's rows for listen ranges
    that no peer matched are left out.
    """
    device_sessions = _by_vrf_and_peer(device)
    batfish_sessions = _by_vrf_and_peer(batfish)
    failures: dict[Any, Any] = {}
    for key in sorted(device_sessions.keys() | batfish_sessions.keys()):
        on_device = device_sessions.get(key)
        in_batfish = batfish_sessions.get(key)
        if bool(on_device) != bool(in_batfish):
            vrf, peer = key
            failures[f"BGP session in VRF {vrf} to {peer}"] = (
                f"device: {_describe(on_device)}, Batfish: {_describe(in_batfish)}"
            )
    return failures


def _by_vrf_and_peer(
    sessions: Sequence[BgpSessionState],
) -> dict[tuple[str, str], bool]:
    """Maps (VRF, peer) to whether any of its listings is established."""
    ret: dict[tuple[str, str], bool] = {}
    for session in sessions:
        try:
            IPv4Address(session.remote_ip)
        except AddressValueError:
            continue
        key = (session.vrf, session.remote_ip)
        ret[key] = ret.get(key, False) or session.established
    return ret


def _describe(established: bool | None) -> str:
    if established is None:
        return "no session"
    return "established" if established else "not established"
