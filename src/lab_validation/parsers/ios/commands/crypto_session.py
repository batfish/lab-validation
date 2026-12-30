"""Parser for "show crypto session detail"."""

from collections.abc import Sequence

from ..models.crypto_session import IosCryptoSession

_STATUSES = frozenset({"UP-ACTIVE", "UP-IDLE", "UP-NO-IKE", "DOWN", "DOWN-NEGOTIATING"})


def parse_show_crypto_session_detail(text: str) -> Sequence[IosCryptoSession]:
    """Parses the interface and status of each session.

    A session starts with an "Interface:" line and has one "Session status:"
    line. The output is empty on a router without crypto configuration.
    """
    if not text.strip():
        return []
    assert text.lstrip().startswith("Crypto session current status"), text
    sessions = []
    interface: str | None = None
    for line in text.splitlines():
        key, _, value = line.partition(":")
        if key == "Interface":
            assert interface is None, f"No status for {interface}"
            interface = value.strip()
        elif key == "Session status":
            status = value.strip()
            assert interface is not None, f"No interface for status {status}"
            assert status in _STATUSES, f"Unknown session status: {status}"
            sessions.append(IosCryptoSession(interface=interface, status=status))
            interface = None
    assert interface is None, f"No status for {interface}"
    return sessions
