# asa_access_group_per_user_override

What a Cisco ASA does with an interface access-list bound with the
`per-user-override` keyword (`access-group FROM_R1 in interface r1
per-user-override`) when no per-user (downloadable) access-list is
installed. For batfish/batfish#5339: Batfish does not recognize the
keyword and drops the whole `access-group` line, so the interface is left
with no inbound access-list and traffic the access-list denies is
permitted in Batfish's model.

`per-user-override` lets an access-list downloaded for a user at
authorization (for example from RADIUS) override the interface
access-list for that user's traffic. This lab has no AAA server and no
authenticated users, so no per-user access-list exists, and the device
should filter with the interface access-list alone, as it would without
the keyword.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
          10.0.1.0/30            10.0.2.0/30
```

r1 and r2 run two multihop eBGP sessions through asa1. Session i is
between loopbacks 10.255.1.i (r1) and 10.255.2.i (r2), and over it r1
sends only 10.1.i.0/24. asa1 does not run BGP; it routes between the two
loopback ranges with static routes and filters with the access-lists
applied inbound on both interfaces:

```
access-list FROM_R1 extended deny tcp host 10.255.1.1 host 10.255.2.1
access-list FROM_R1 extended permit ip any any
access-list FROM_R2 extended deny tcp host 10.255.2.1 host 10.255.1.1
access-list FROM_R2 extended permit ip any any
access-group FROM_R1 in interface r1 per-user-override
access-group FROM_R2 in interface r2 per-user-override
```

Both interfaces are at security level 0 with `same-security-traffic
permit inter-interface`. Session 1 is denied in both directions, so it
cannot come up from either end, and stays down by design (no check
asserts it). Session 2 matches only `permit ip any any` and is the
control.

`terminal width 511` is the first line of asa1's startup config because
the console that loads the startup config wraps lines longer than 80
characters.

## What the device does

asa1 (ASAv 9.5(2)204) accepts both `access-group` lines and keeps the
keyword in `show running-config` (`configs/asa1/show_running-config.txt`).
With no per-user access-list installed, the interface access-lists take
effect: session 1 stays in `Connect`/`Active` on r1 and r2 and only
session 2 is established. r2's routing table holds 10.1.2.0/24 via
10.255.1.2 and no 10.1.1.0/24.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/r2/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the session
states, `show/r2/vtysh_-c_'show_ip_route_vrf_all_json'.txt` for r2's
routes and `show/asa1/show_access-list.txt` for the hit counts.

## What Batfish should show

r2's BGP and main RIBs should hold 10.1.2.0/24 from 10.255.1.2 and no
10.1.1.0/24, as if the lines read `access-group FROM_R1 in interface r1`
and `access-group FROM_R2 in interface r2`. If Batfish drops the lines,
session 1 comes up in its model, which shows up as an extra route for
10.1.1.0/24 on r2 in `test_main_rib_routes` and `test_bgp_rib_routes`.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
