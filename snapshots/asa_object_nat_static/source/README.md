# asa_object_nat_static

What a Cisco ASA does with connections from its outside interface to
the mapped addresses of static object NATs, for batfish/batfish#3086
(ASA object NAT). The ASA translates the destination from the mapped to
the real address before it evaluates the inbound access-list, so the
access-list must name the real address (ASA 8.3 and later). A static
object NAT with port translation (`service tcp bgp bgp`) translates the
address of connections to its port.

The real and mapped ports of that rule are both 179 (BGP). The lab shows
neither a rewritten port nor what asa1 does with other ports of
203.0.113.7.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
        203.0.113.0/24            10.1.2.0/24
  r1 .1, .11-.13   outside .2   inside .1   r2 .10, .21-.23
```

asa1's NATs and its outside access-list:

```
object network SRV1
 host 10.1.2.21
 nat (inside,outside) static 203.0.113.5
object network SRV2
 host 10.1.2.22
 nat (inside,outside) static 203.0.113.6
object network SRV3
 host 10.1.2.23
 nat (inside,outside) static 203.0.113.7 service tcp bgp bgp
access-list OUTSIDE_IN extended permit tcp 203.0.113.0 255.255.255.0 host 10.1.2.21 eq bgp
access-list OUTSIDE_IN extended permit tcp 203.0.113.0 255.255.255.0 host 203.0.113.6 eq bgp
access-list OUTSIDE_IN extended permit tcp 203.0.113.0 255.255.255.0 host 10.1.2.23 eq bgp
access-list OUTSIDE_IN extended permit icmp any any
access-group OUTSIDE_IN in interface outside
```

r1 runs one eBGP session with each mapped address, and r2 one with
each of r1's addresses, from the real address:

| session | r1 end       | r1 peers with | asa1 translates to        | access-list permits | r2 sends     |
| ------- | ------------ | ------------- | ------------------------- | ------------------- | ------------ |
| 1       | 203.0.113.11 | 203.0.113.5   | 10.1.2.21                 | real address        | 10.20.1.0/24 |
| 2       | 203.0.113.12 | 203.0.113.6   | 10.1.2.22                 | mapped address only | 10.20.2.0/24 |
| 3       | 203.0.113.13 | 203.0.113.7   | 10.1.2.23 (port 179 only) | real address        | 10.20.3.0/24 |

r2 is `passive` on every session, so every connection is opened by r1
from the outside and its first packet has to pass `OUTSIDE_IN`. (A
connection opened from the inside would pass without it, and its
replies would match the connection.) r1 reaches the mapped addresses by
static /32 routes via asa1's outside address 203.0.113.2, not by proxy
ARP. asa1 does not translate the BGP NEXT_HOP attribute, so r2's
outbound route-maps set each route's next hop to the session's mapped
address.

r2 also has 203.0.113.5-7 on its loopback. No packet reaches r2 with one
of them as destination, since asa1 translates them first. They are there
for models that pick the candidate peer of a BGP session by the owner of
its peer address before tracing the session's packets: without them no
node owns r1's peer addresses and no model would establish any of the
sessions, whatever it does with the NATs.

`terminal width 511` is the first line of asa1's startup config because
the console that loads it wraps lines longer than 80 characters.

## What the device does

asa1 (ASAv 9.5(2)204) translates r1's SYN to 203.0.113.5 to 10.1.2.21,
the access-list line for 10.1.2.21 permits it, and session 1 comes up.
The SYN to 203.0.113.6 is translated to 10.1.2.22, matches no permit line
(the line for 203.0.113.6 does not match the translated packet) and is
dropped, so session 2 stays down by design (it has no BGP check in
`checks.yaml`; a `packet_tracer` check asserts the drop). The SYN to
203.0.113.7 port 179 is translated by the NAT with port translation to
10.1.2.23 port 179, permitted by the line for 10.1.2.23, and session 3
comes up. r1 learns 10.20.1.0/24 and 10.20.3.0/24, and not 10.20.2.0/24.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the
session states and `show/r1/vtysh_-c_'show_ip_route_vrf_all_json'.txt`
for r1's routes.

## What Batfish should show

r1's BGP and main RIBs should hold 10.20.1.0/24 via 203.0.113.5 and
10.20.3.0/24 via 203.0.113.7, and no 10.20.2.0/24. A model that
evaluates the access-list before the destination translation establishes
session 2 and not session 1. A model that drops the NAT with port
translation cannot establish session 3 and has no 10.20.3.0/24 on r1.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
