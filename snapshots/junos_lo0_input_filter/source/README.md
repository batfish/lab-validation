# junos_lo0_input_filter

What vJunos-router 25.4R1.12 does with an input firewall filter on
`lo0.0`: the filter applies to every packet addressed to the router
itself, whichever interface it arrives on, and not only to packets that
arrive on lo0. Batfish attaches the filter to lo0 as that interface's
incoming filter and does not apply it to traffic that arrives on
ge-0/0/0 for one of the router's own addresses
(batfish/batfish#2764).

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31
    r1 ge-0/0/1 -- r3 ge-0/0/0   10.0.13.0/31

OSPF area 0 runs on every link and loopback. r1 (1.1.1.1), r2 (2.2.2.2)
and r3 (3.3.3.3) are in AS 65000; r1 has iBGP sessions to r2 and r3
between loopbacks (`local-address`). r2 advertises static
10.22.22.0/24 and r3 advertises static 10.33.33.0/24 to r1.

r1's `lo0.0` carries `filter input LO0-IN`:

| Term               | Match                     | Action   |
| ------------------ | ------------------------- | -------- |
| `DENY-R2-LOOPBACK` | source-address 2.2.2.2/32 | `reject` |
| `DEFAULT`          | any                       | `accept` |

| Session | On the device                                                     |
| ------- | ----------------------------------------------------------------- |
| r1--r2  | stays down (Active/Connect): r1 rejects r2's packets from 2.2.2.2 |
| r1--r3  | Established: control case, the filter passes r3's packets         |

On the device r1 has 10.33.33.0/24 from r3 and no route for
10.22.22.0/24. OSPF comes up on both links, since its packets come from
the interface addresses and not from 2.2.2.2. A ping from r2 to 1.1.1.1
sourced from 2.2.2.2 is answered by "Communication prohibited by filter"
from 10.0.12.0. Deactivating the filter on r1 brings the r1--r2 session
up and r1 learns 10.22.22.0/24; activating it again takes the session
down when the hold timer expires.

Committing the filter prints `warning: requires 'L2 and L3 Filters'
license`; the filter is enforced all the same.

The r1--r2 session stays down by design, so `checks.yaml` has no check
for it. `checks.yaml` checks that OSPF carries the loopbacks, that the
r1--r3 session is Established on both ends, and that r1 has r3's
10.33.33.0/24.

What to read: `show/r1/show_bgp_neighbor_|_display_json.txt` for the
state of each session, and `show/r1/show_route_|_display_json.txt` for
the BGP routes r1 has.

## Build

Built with `lab_builder` (see `infra/README.md`).
