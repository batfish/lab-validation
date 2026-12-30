# asa_access_group_global

What a Cisco ASA does with an interface access-list and a global
access-list together (`access-group OUTSIDE_IN in interface outside` and
`access-group GLOBAL_IN global`). For batfish/batfish#10683: Batfish sets
the global access-list as the inbound filter of every interface, replacing
the interface's own access-list, while the ASA applies the interface
access-list first, then the global access-list, then the implicit deny.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
          10.0.1.0/30            10.0.2.0/30
        nameif outside        nameif inside
```

r1 and r2 run four multihop eBGP sessions through asa1. Session i is
between loopbacks 10.255.1.i (r1) and 10.255.2.i (r2), and over it r1
sends only 10.1.i.0/24. asa1 does not run BGP; it routes between the two
loopback ranges with static routes and filters with:

```
access-list OUTSIDE_IN extended deny tcp any host 10.255.2.1 eq bgp
access-list OUTSIDE_IN extended permit tcp any host 10.255.2.2 eq bgp
access-list GLOBAL_IN extended permit tcp any host 10.255.2.1 eq bgp
access-list GLOBAL_IN extended permit tcp any host 10.255.2.3 eq bgp
access-group OUTSIDE_IN in interface outside
access-group GLOBAL_IN global
```

Both interfaces are at security level 0 with `same-security-traffic
permit inter-interface`, and asa1 has `arp permit-nonconnected` (see
below). inside has no access-list of its own, so GLOBAL_IN alone filters
what r2 sends; it permits nothing to 10.255.1.0/24, so r2 cannot open any
session, and a session comes up only
if asa1 lets r1's connection in through outside. The ASA lets the replies
of a permitted connection through without consulting an access-list.

| session | r2 address | OUTSIDE_IN | GLOBAL_IN | device                          |
| ------- | ---------- | ---------- | --------- | ------------------------------- |
| 1       | 10.255.2.1 | deny       | permit    | down: the interface list denies |
| 2       | 10.255.2.2 | permit     | no match  | up: the interface list permits  |
| 3       | 10.255.2.3 | no match   | permit    | up: the global list permits     |
| 4       | 10.255.2.4 | no match   | no match  | down: implicit deny             |

Sessions 1 and 4 stay down by design (no check asserts it).

`terminal width 511` is the first line of asa1's startup config because
the console that loads the startup config wraps lines longer than 80
characters. `arp permit-nonconnected` is there because r1 and r2 send their
ARP requests for asa1 with a loopback (10.255.1.x, 10.255.2.x) as the
sender address, the source of the BGP packet that needs the entry. Without
the command asa1 does not answer a request whose sender is outside the
interface's subnet, so once r1's or r2's ARP entry for asa1 expires, every
session through asa1 goes down and stays down.

## What the device does

asa1 (ASAv 9.5(2)204) decides as the table says. `checks.yaml` runs its
packet-tracer for the first packet of each session as it enters outside,
and requires the verdict and the access-list line the device names:
session 1 is dropped by the OUTSIDE_IN deny, session 2 allowed by the
OUTSIDE_IN permit, session 3 allowed by the GLOBAL_IN permit and session 4
dropped by the implicit rule. Sessions 2 and 3 are established and r2's
routing table holds 10.1.2.0/24 via 10.255.1.2 and 10.1.3.0/24 via
10.255.1.3, and no 10.1.1.0/24 or 10.1.4.0/24.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/r2/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the session
states, `show/r2/vtysh_-c_'show_ip_route_vrf_all_json'.txt` for r2's
routes and `show/asa1/show_access-list.txt` for the access-lists and
their hit counts.

## What Batfish should show

r2's BGP and main RIBs should hold 10.1.2.0/24 from 10.255.1.2 and
10.1.3.0/24 from 10.255.1.3, and nothing else from r1. If Batfish filters
outside with GLOBAL_IN alone, session 1 comes up and session 2 does not in
its model, which shows up in `test_main_rib_routes` and
`test_bgp_rib_routes` on r2 as an extra route for 10.1.1.0/24 and a
missing route for 10.1.2.0/24.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
