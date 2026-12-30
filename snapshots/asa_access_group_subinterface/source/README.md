# asa_access_group_subinterface

What a Cisco ASA does with an interface access-list bound by `nameif` to
a VLAN subinterface (`access-group test in interface test`, where `test`
is the nameif of a dot1q subinterface whose parent has no nameif). For
batfish/batfish#8083, which reports that Batfish does not tie such an
`access-group` to the subinterface. Batfish's master, as of
batfish/batfish#10753, already applies `test` to it and matches the
devices here, so the lab has no expected failure and guards that
behavior.

The issue's interface is `Port-channel6.224`. ASAv does not support
EtherChannel (ASAv 9.5 rejects `interface Port-channel6` as invalid
input), so this lab uses a subinterface of a GigabitEthernet. It keeps the
rest of the issue's interface stanza: the parent with `no nameif`, `no
security-level` and `no ip address`, the subinterface's `vlan 224`, an
address with a `standby` address, and an access-list with the same name as
the nameif.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
   eth1.224   GigabitEthernet0/0.224   GigabitEthernet0/1   eth1
           VLAN 224, 10.0.1.0/29          10.0.2.0/30
```

asa1's configuration for the link to r1:

```
interface GigabitEthernet0/0
 no nameif
 no security-level
 no ip address
interface GigabitEthernet0/0.224
 vlan 224
 nameif test
 security-level 0
 ip address 10.0.1.1 255.255.255.248 standby 10.0.1.3
```

r1 tags VLAN 224 on `eth1.224`, which the topology's `exec` lines create;
`eth1` itself has no address.

r1 and r2 run two multihop eBGP sessions through asa1. Session i is
between loopbacks 10.255.1.i (r1) and 10.255.2.i (r2), and over it r1
sends only 10.1.i.0/24. asa1 does not run BGP; it routes between the two
loopback ranges with static routes and filters with an access-list applied
inbound on each interface:

```
access-list test extended deny tcp host 10.255.1.1 host 10.255.2.1
access-list test extended permit ip any any
access-list FROM_R2 extended deny tcp host 10.255.2.1 host 10.255.1.1
access-list FROM_R2 extended permit ip any any
access-group test in interface test
access-group FROM_R2 in interface r2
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

asa1 (ASAv 9.5(2)204) accepts the configuration and filters with `test` on
the subinterface: `show access-list` (`show/asa1/show_access-list.txt`)
counts hits on line 1 of `test`, the deny for session 1. (Whether `permit ip
any any` counts hits depends on which router opened session 2: replies
within a connection the ASA already permitted are not matched against the
access-list.) Session 1 stays in `Connect`/`Active` on r1 and r2,
and only session 2 is established. r2's routing table holds 10.1.2.0/24
via 10.255.1.2 and no 10.1.1.0/24. This held across fresh deploys, with
the sessions cleared from either side, with either router made passive so
that only the other opens the sessions, and after `clear conn all` on
asa1.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/r2/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the session
states, `show/r2/vtysh_-c_'show_ip_route_vrf_all_json'.txt` for r2's
routes and `show/asa1/show_conn.txt` for the connection asa1 permitted.

## What Batfish should show

r2's BGP and main RIBs should hold 10.1.2.0/24 from 10.255.1.2 and no
10.1.1.0/24. If Batfish does not apply `test` to the subinterface, r1 can
open session 1 in its model (asa1 permits r1's SYN, and the reply is
permitted as part of the same connection), which shows up as an extra
route for 10.1.1.0/24 on r2 in `test_main_rib_routes` and
`test_bgp_rib_routes`.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
