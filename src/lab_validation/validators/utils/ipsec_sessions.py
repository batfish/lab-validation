"""Comparison of the IPsec tunnels of a device with Batfish's."""

from collections.abc import Sequence
from typing import Any

import attr

from lab_validation.validators.batfish_models.ipsec import IpsecSession

_ESTABLISHED = "IPSEC_SESSION_ESTABLISHED"


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class DeviceIpsecTunnel:
    """One tunnel a device lists. ``state`` is what the failure message shows."""

    interface: str
    up: bool
    state: str


def compare_ipsec_sessions(
    device: Sequence[DeviceIpsecTunnel], batfish: Sequence[IpsecSession]
) -> dict[Any, Any]:
    """Fails each tunnel that is up on one side only.

    Tunnels are matched by the node's own tunnel interface name. A tunnel that
    neither side has up passes, whether or not both list it. Batfish has a
    tunnel up if any of its rows is established.
    """
    device_tunnels = {tunnel.interface: tunnel for tunnel in device}
    assert len(device_tunnels) == len(device), f"Repeated tunnel name: {device}"
    statuses: dict[str, set[str]] = {}
    for session in batfish:
        statuses.setdefault(session.tunnel_interface, set()).add(session.status)

    failures: dict[Any, Any] = {}
    for name in sorted(device_tunnels.keys() | statuses.keys()):
        tunnel = device_tunnels.get(name)
        in_batfish = statuses.get(name, set())
        if (tunnel is not None and tunnel.up) != (_ESTABLISHED in in_batfish):
            on_device = "no tunnel" if tunnel is None else tunnel.state
            batfish_state = ", ".join(sorted(in_batfish)) or "no session"
            failures[f"IPsec tunnel {name}"] = (
                f"device: {on_device}, Batfish: {batfish_state}"
            )
    return failures
