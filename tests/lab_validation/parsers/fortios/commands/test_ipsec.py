import pytest

from lab_validation.parsers.fortios.commands.ipsec import (
    parse_get_vpn_ipsec_tunnel_summary,
)
from lab_validation.parsers.fortios.models.ipsec import FortiosIpsecTunnel


def test_parse_get_vpn_ipsec_tunnel_summary() -> None:
    text = """\
'matched'  10.0.34.2:0  selectors(total,up): 1/1  rx(pkt,err): 0/0  tx(pkt,err): 0/2
'mismatched'  10.0.12.2:0  selectors(total,up): 1/0  rx(pkt,err): 0/0  tx(pkt,err): 0/0
"""
    assert parse_get_vpn_ipsec_tunnel_summary(text) == [
        FortiosIpsecTunnel(name="matched", selectors_total=1, selectors_up=1),
        FortiosIpsecTunnel(name="mismatched", selectors_total=1, selectors_up=0),
    ]


def test_parse_empty_output() -> None:
    assert parse_get_vpn_ipsec_tunnel_summary("") == []


def test_parse_unexpected_line() -> None:
    with pytest.raises(AssertionError):
        parse_get_vpn_ipsec_tunnel_summary("Command fail. Return code -61")
