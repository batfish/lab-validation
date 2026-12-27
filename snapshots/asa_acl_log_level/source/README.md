# asa_acl_log_level

What a Cisco ASA does with an extended access-list line whose `log` option
names a severity keyword (`log warnings`), or gives `interval` without a
level (`log interval 60`). For batfish/batfish#10632: Batfish rejects
those forms and drops the whole line, so a `deny` line written with them
is lost and the `permit ip any any` after it matches the traffic instead.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
          10.0.1.0/30            10.0.2.0/30
```

r1 and r2 run twelve multihop eBGP sessions through asa1. Session i is
between loopbacks 10.255.1.i (r1) and 10.255.2.i (r2), and over it r1
sends only 10.1.i.0/24. asa1 does not run BGP; it routes between the two
loopback ranges with static routes and filters with the access-lists
applied inbound on both interfaces (`access-group FROM_R1 in interface
r1`, `access-group FROM_R2 in interface r2`). Both interfaces are at
security level 0 with `same-security-traffic permit inter-interface`.

Line i of each access-list denies TCP between the two loopbacks of
session i, so session i cannot come up from either end. The lines differ
only in the `log` option. Line 12 is `permit ip any any`, so session 12
is the control.

| session | `log` option as configured       | as asa1's `show running-config` prints it |
| ------- | -------------------------------- | ----------------------------------------- |
| 1       | `log`                            | `log`                                     |
| 2       | `log 4`                          | `log warnings`                            |
| 3       | `log 4 interval 300`             | `log warnings`                            |
| 4       | `log default`                    | `log default`                             |
| 5       | `log disable`                    | `log disable`                             |
| 6       | `log warnings`                   | `log warnings`                            |
| 7       | `log informational`              | `log`                                     |
| 8       | `log informational interval 300` | `log`                                     |
| 9       | `log interval 300`               | `log`                                     |
| 10      | `log interval 60`                | `log interval 60`                         |
| 11      | `log warnings interval 60`       | `log warnings interval 60`                |
| 12      | none (no deny line)              |                                           |

The device prints a level as its keyword, and leaves out the level when
it is the default (informational, 6) and the interval when it is the
default (300 seconds). The snapshot's config for asa1 is that printed
form, so the forms Batfish sees are `log`, `log warnings`, `log default`,
`log disable`, `log interval 60` and `log warnings interval 60`.

`terminal width 511` is the first line of asa1's startup config because
the console that loads the startup config wraps lines longer than 80
characters, and the loader then stalls on the first long access-list
line.

## What the device does

asa1 (ASAv 9.5(2)204) accepts every form above, and every deny line
takes effect: sessions 1 to 11 stay in `Connect` on both r1 and r2, and
only session 12 is established. r2's routing table holds 10.1.12.0/24 via
10.255.1.12 and none of 10.1.1.0/24 to 10.1.11.0/24. The `log` option,
in any of its forms, does not change what a line matches or its action.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/r2/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the session
states and `show/r2/vtysh_-c_'show_ip_route_vrf_all_json'.txt` for r2's
routes.

## What Batfish should show

r2's BGP and main RIBs should hold 10.1.12.0/24 from 10.255.1.12 and none
of 10.1.1.0/24 to 10.1.11.0/24, and r1's tables should show no routes
from r2. A deny line Batfish drops lets its session come up in Batfish's
model, which shows up as an extra route for 10.1.i.0/24 on r2 in
`test_main_rib_routes` and `test_bgp_rib_routes`.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
