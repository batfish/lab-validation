# iosxe_nat_static_alias

What a Cisco IOS-XE router (CSR1000v 17.3.8a) does with ARP for the
inside global address of a static inside source NAT when that address
lies on the subnet of one of its interfaces. For batfish/batfish#8272:
IOS-XE adds the inside global address as an IP alias and answers ARP for
it (unless the rule says `no-alias`), so traffic a neighbor on that subnet
sends to the address reaches the router, which translates it back to the
inside local address. Batfish gives the address no ARP owner, so return
traffic to it ends on the neighbor's subnet and never reaches the NAT.

## Topology

```
r1 (FRR, AS 65001) -- csr1 (CSR1000v) -- r2 (FRR, AS 65002)
        203.0.113.0/24            10.1.2.0/24
  r1 .1, .11-.13   Gi2 .2 (nat outside)   Gi3 .1 (nat inside)   r2 .10
```

csr1 has three static inside source NATs, for r2's loopback addresses:

```
ip nat inside source static 10.20.0.1 203.0.113.5
ip nat inside source static 10.20.0.2 198.51.100.2
ip nat inside source static 10.20.0.3 203.0.113.6 no-alias
ip route 10.20.0.0 255.255.255.0 10.1.2.10
```

203.0.113.5 and 203.0.113.6 are on the outside subnet 203.0.113.0/24, and
no interface has either of them. 198.51.100.2 is on no subnet of csr1; r1
reaches 198.51.100.0/24 by a static route via csr1's 203.0.113.2.

r2 opens three multihop eBGP sessions to r1. Session i runs from r2's
10.20.0.i to r1's 203.0.113.1i (a secondary /32 on r1's eth1), and over
it r2 sends only 10.30.i.0/24. r1 has no route to 10.1.2.0/24 or
10.20.0.0/24, and only listens (`bgp listen range` 203.0.113.0/24,
198.51.100.0/24 and 10.0.0.0/8): it sees each peer at its translated
address. The range 10.0.0.0/8 matches no packet that reaches r1 on the
device; it is there for models that choose a session's listener by the
initiator's untranslated address before tracing its packets.

| session | r2 address | r1 sees the peer at      | how r1 reaches it                      |
| ------- | ---------- | ------------------------ | -------------------------------------- |
| 1       | 10.20.0.1  | 203.0.113.5              | connected subnet: ARP for 203.0.113.5  |
| 2       | 10.20.0.2  | 198.51.100.2             | static route via 203.0.113.2 (control) |
| 3       | 10.20.0.3  | 203.0.113.6 (`no-alias`) | connected subnet: ARP for 203.0.113.6  |

csr1 does not translate the BGP NEXT_HOP attribute, so r2's outbound
route-maps set each session's next hop to its inside global address.

The secondary addresses on r1 are /32s rather than /24s, as in
`asa_static_nat_proxy_arp`, whose README found that FRR 10.7's zebra does
not install an interface's connected route at boot when it has a second
address in the same /24.

## What the device does

csr1 lists 203.0.113.5 as a dynamic IP alias and answers r1's ARP request
for it with the MAC address of GigabitEthernet2, so r1 sends the packets
of session 1 to csr1, which translates 203.0.113.5 back to 10.20.0.1 and
routes them to r2. Sessions 1 and 2 are established, and r1 learns
10.30.1.0/24 via 203.0.113.5 and 10.30.2.0/24 via 198.51.100.2. With
`no-alias` csr1 creates no alias for 203.0.113.6 and does not answer ARP
for it, so r1's ARP entry for it fails and session 3 stays down by design
(it has no check in `checks.yaml`); r1 has no 10.30.3.0/24.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the
session states and `show/r1/vtysh_-c_'show_ip_route_vrf_all_json'.txt`
for r1's routes.

## What Batfish should show

r1's BGP and main RIBs should hold 10.30.1.0/24 via 203.0.113.5 and
10.30.2.0/24 via 198.51.100.2, and no 10.30.3.0/24; r2 should learn
192.0.2.1/32 from r1. A model in which 203.0.113.5 has no ARP owner cannot
establish session 1, which shows up as a missing 10.30.1.0/24 on r1 in
`test_main_rib_routes` and `test_bgp_rib_routes`. A model that answers ARP
for 203.0.113.6 too, ignoring `no-alias`, establishes session 3 and adds
10.30.3.0/24.
