"""Outputs are from two CSR1000v routers (IOS-XE 17.3.8)."""

import pytest

from lab_validation.parsers.ios.commands.crypto_session import (
    parse_show_crypto_session_detail,
)
from lab_validation.parsers.ios.models.crypto_session import IosCryptoSession

# Both tunnels up.
_BOTH_UP = """\
Crypto session current status

Code: C - IKE Configuration mode, D - Dead Peer Detection
K - Keepalives, N - NAT-traversal, T - cTCP encapsulation
X - IKE Extended Authentication, F - IKE Fragmentation
R - IKE Auto Reconnect, U - IKE Dynamic Route Update
S - SIP VPN

Interface: Tunnel1
Uptime: 00:00:17
Session status: UP-ACTIVE
Peer: 10.0.21.2 port 500 fvrf: (none) ivrf: (none)
      Phase1_id: 10.0.21.2
      Desc: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.21.1/500 remote 10.0.21.2/500 Active
          Capabilities:(none) connid:1002 lifetime:23:59:42
  Session ID: 0
  IKEv1 SA: local 10.0.21.1/500 remote 10.0.21.2/500 Active
          Capabilities:(none) connid:1004 lifetime:23:59:51
  IPSEC FLOW: permit ip 0.0.0.0/0.0.0.0 0.0.0.0/0.0.0.0
        Active SAs: 4, origin: crypto map
        Inbound:  #pkts dec'ed 5 drop 0 life (KB/Sec) 4608000/3591
        Outbound: #pkts enc'ed 5 drop 0 life (KB/Sec) 4608000/3591

Interface: Tunnel0
Uptime: 00:00:17
Session status: UP-ACTIVE
Peer: 10.0.12.2 port 500 fvrf: (none) ivrf: (none)
      Phase1_id: 10.0.12.2
      Desc: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Active
          Capabilities:(none) connid:1003 lifetime:23:59:51
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Active
          Capabilities:(none) connid:1001 lifetime:23:59:42
  IPSEC FLOW: permit ip 0.0.0.0/0.0.0.0 0.0.0.0/0.0.0.0
        Active SAs: 4, origin: crypto map
        Inbound:  #pkts dec'ed 5 drop 0 life (KB/Sec) 4608000/3591
        Outbound: #pkts enc'ed 5 drop 0 life (KB/Sec) 4608000/3591
"""

# Tunnel0 has a mismatched pre-shared key, and GigabitEthernet2 also has a
# crypto map to a peer that does not exist.
_DOWN_AND_CRYPTO_MAP = """\
Crypto session current status

Code: C - IKE Configuration mode, D - Dead Peer Detection
K - Keepalives, N - NAT-traversal, T - cTCP encapsulation
X - IKE Extended Authentication, F - IKE Fragmentation
R - IKE Auto Reconnect, U - IKE Dynamic Route Update
S - SIP VPN


Interface: Tunnel1
Uptime: 00:01:55
Session status: UP-ACTIVE
Peer: 10.0.21.2 port 500 fvrf: (none) ivrf: (none)
      Phase1_id: 10.0.21.2
      Desc: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.21.1/500 remote 10.0.21.2/500 Active
          Capabilities:(none) connid:1006 lifetime:23:58:04
  IPSEC FLOW: permit ip 0.0.0.0/0.0.0.0 0.0.0.0/0.0.0.0
        Active SAs: 2, origin: crypto map
        Inbound:  #pkts dec'ed 28 drop 0 life (KB/Sec) 4607996/3484
        Outbound: #pkts enc'ed 27 drop 0 life (KB/Sec) 4607998/3484

Interface: Tunnel0
Session status: DOWN-NEGOTIATING
Peer: 10.0.12.2 port 500 fvrf: (none) ivrf: (none)
      Desc: (none)
      Phase1_id: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Inactive
          Capabilities:(none) connid:1008 lifetime:0
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Inactive
          Capabilities:(none) connid:1010 lifetime:0
  IPSEC FLOW: permit ip 0.0.0.0/0.0.0.0 0.0.0.0/0.0.0.0
        Active SAs: 0, origin: crypto map
        Inbound:  #pkts dec'ed 0 drop 0 life (KB/Sec) 0/0
        Outbound: #pkts enc'ed 0 drop 0 life (KB/Sec) 0/0

Interface: GigabitEthernet2
Session status: DOWN
Peer: 10.0.12.99 port 500 fvrf: (none) ivrf: (none)
      Desc: (none)
      Phase1_id: (none)
  IPSEC FLOW: permit ip host 10.255.0.1 host 10.99.0.1
        Active SAs: 0, origin: crypto map
        Inbound:  #pkts dec'ed 0 drop 0 life (KB/Sec) 0/0
        Outbound: #pkts enc'ed 0 drop 0 life (KB/Sec) 0/0

Interface: GigabitEthernet2
Session status: DOWN-NEGOTIATING
Peer: 10.0.12.2 port 500 fvrf: (none) ivrf: (none)
      Desc: (none)
      Phase1_id: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Inactive
          Capabilities:(none) connid:1009 lifetime:0
"""

# Tunnel0 is shut, and the IKE SAs have been cleared.
_SHUT_TUNNEL = """\
Crypto session current status

Code: C - IKE Configuration mode, D - Dead Peer Detection
K - Keepalives, N - NAT-traversal, T - cTCP encapsulation
X - IKE Extended Authentication, F - IKE Fragmentation
R - IKE Auto Reconnect, U - IKE Dynamic Route Update
S - SIP VPN


Interface: Tunnel1
Session status: UP-NO-IKE
Peer: 10.0.21.2 port 500 fvrf: (none) ivrf: (none)
      Desc: (none)
      Phase1_id: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.21.1/500 remote 10.0.21.2/500 Inactive
          Capabilities:(none) connid:1002 lifetime:0
  Session ID: 0
  IKEv1 SA: local 10.0.21.1/500 remote 10.0.21.2/500 Inactive
          Capabilities:(none) connid:1004 lifetime:0
  IPSEC FLOW: permit ip 0.0.0.0/0.0.0.0 0.0.0.0/0.0.0.0
        Active SAs: 4, origin: crypto map
        Inbound:  #pkts dec'ed 13 drop 0 life (KB/Sec) 4607999/3547
        Outbound: #pkts enc'ed 13 drop 0 life (KB/Sec) 4607999/3547

Interface: (unknown)
Session status: DOWN-NEGOTIATING
Peer: 10.0.12.2 port 500 fvrf: (none) ivrf: (none)
      Desc: (none)
      Phase1_id: (none)
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Inactive
          Capabilities:(none) connid:1003 lifetime:0
  Session ID: 0
  IKEv1 SA: local 10.0.12.1/500 remote 10.0.12.2/500 Inactive
          Capabilities:(none) connid:1001 lifetime:0
"""


def _session(interface: str, status: str) -> IosCryptoSession:
    return IosCryptoSession(interface=interface, status=status)


def test_tunnels_up() -> None:
    assert parse_show_crypto_session_detail(_BOTH_UP) == [
        _session("Tunnel1", "UP-ACTIVE"),
        _session("Tunnel0", "UP-ACTIVE"),
    ]


def test_down_tunnel_and_crypto_map() -> None:
    assert parse_show_crypto_session_detail(_DOWN_AND_CRYPTO_MAP) == [
        _session("Tunnel1", "UP-ACTIVE"),
        _session("Tunnel0", "DOWN-NEGOTIATING"),
        _session("GigabitEthernet2", "DOWN"),
        _session("GigabitEthernet2", "DOWN-NEGOTIATING"),
    ]


def test_shut_tunnel() -> None:
    assert parse_show_crypto_session_detail(_SHUT_TUNNEL) == [
        _session("Tunnel1", "UP-NO-IKE"),
        _session("(unknown)", "DOWN-NEGOTIATING"),
    ]


def test_no_tunnels() -> None:
    # A router without crypto configuration prints an empty line.
    assert parse_show_crypto_session_detail("\n") == []


@pytest.mark.parametrize(
    "text",
    [
        "% Invalid input detected at '^' marker.",
        "Crypto session current status\n\nInterface: Tunnel0\n",
        "Crypto session current status\n\nSession status: DOWN\n",
        "Crypto session current status\n\nInterface: Tunnel0\nSession status: UP\n",
    ],
)
def test_unexpected_output(text: str) -> None:
    with pytest.raises(AssertionError):
        parse_show_crypto_session_detail(text)


def test_trailing_spaces() -> None:
    # The router pads the status.
    text = (
        "Crypto session current status\n\n"
        "Interface: Tunnel0\nSession status: UP-ACTIVE     \n"
    )
    assert parse_show_crypto_session_detail(text) == [_session("Tunnel0", "UP-ACTIVE")]
