from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.utils.ipsec_sessions import (
    DeviceIpsecTunnel,
    compare_ipsec_sessions,
)

_UP = "IPSEC_SESSION_ESTABLISHED"
_DOWN = "IKE_PHASE1_FAILED"


def _device(up: bool, name: str = "Tunnel0") -> DeviceIpsecTunnel:
    return DeviceIpsecTunnel(interface=name, up=up, state="up" if up else "down")


def _batfish(status: str, name: str = "Tunnel0") -> IpsecSession:
    return IpsecSession(tunnel_interface=name, status=status)


def test_same_state_passes() -> None:
    assert compare_ipsec_sessions([_device(True)], [_batfish(_UP)]) == {}
    assert compare_ipsec_sessions([_device(False)], [_batfish(_DOWN)]) == {}


def test_down_on_one_side_and_absent_on_the_other_passes() -> None:
    assert compare_ipsec_sessions([_device(False)], []) == {}
    assert compare_ipsec_sessions([], [_batfish("MISSING_END_POINT")]) == {}


def test_any_established_row_is_up() -> None:
    batfish = [_batfish(_DOWN), _batfish(_UP)]
    assert compare_ipsec_sessions([_device(True)], batfish) == {}


def test_up_on_device_only() -> None:
    assert compare_ipsec_sessions([_device(True)], [_batfish(_DOWN)]) == {
        "IPsec tunnel Tunnel0": "device: up, Batfish: IKE_PHASE1_FAILED"
    }
    assert compare_ipsec_sessions([_device(True)], []) == {
        "IPsec tunnel Tunnel0": "device: up, Batfish: no session"
    }


def test_up_in_batfish_only() -> None:
    assert compare_ipsec_sessions([_device(False)], [_batfish(_UP)]) == {
        "IPsec tunnel Tunnel0": "device: down, Batfish: IPSEC_SESSION_ESTABLISHED"
    }
    assert compare_ipsec_sessions([], [_batfish(_UP)]) == {
        "IPsec tunnel Tunnel0": "device: no tunnel, Batfish: IPSEC_SESSION_ESTABLISHED"
    }
