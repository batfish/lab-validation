# eos_route_map_set_community_delete_additive

Arista cEOS lab for one route-map clause that has both
`set community ... additive` and `set community ... delete`. It shows
that EOS applies both lines: it adds the additive line's communities and
removes the delete line's, and the delete comes last
(batfish/batfish#10945).

The form of the clause in the issue, as `r1` has it for 10.1.0.1/32:

```
route-map RM permit 10
   match ip address prefix-list PL1
   set community 7:7 additive
   set community 100:1 delete
```

Built with cEOS-lab 4.37.1F on x86_64.

## Topology

```
   r1 (AS 65001)                           r2 (AS 65002)
   Et1 10.0.0.0/31 ----------------------- Et1 10.0.0.1/31
   Lo1-Lo4 10.1.0.1-4/32
```

- One eBGP IPv4 session on Ethernet1, with `send-community` on r1.
- r1 redistributes its four loopback /32s with `RM-CONN`, which sets
  communities 3:3 and 100:1, and advertises them to r2 through the
  outbound route-map `RM`. Each prefix takes its own clause (a
  prefix-list in each), so one map holds all four cases.
- r2 has no policy and keeps the communities the routes arrive with.

## What the device does

Every route leaves r1's BGP table with communities 3:3 and 100:1.

| Prefix      | Clause of `RM`                                                | Communities at r2 |
| ----------- | ------------------------------------------------------------- | ----------------- |
| 10.1.0.1/32 | 10 `set community 7:7 additive`, `set community 100:1 delete` | 3:3, 7:7          |
| 10.1.0.2/32 | 20 `set community 100:1 delete`                               | 3:3               |
| 10.1.0.3/32 | 30 `set community 7:7 additive`                               | 3:3, 7:7, 100:1   |
| 10.1.0.4/32 | 40 `set community 7:7 delete`, `set community 7:7 additive`   | 3:3, 100:1        |

10.1.0.1 is the issue's case: 7:7 is added and 100:1 removed.
10.1.0.2 and 10.1.0.3 show each line alone. 10.1.0.4 shows the order:
a community that the clause both adds and deletes is not sent, so EOS
applies the delete after the additive line.

The order in which the two lines are entered does not matter. With the
delete line entered first, in the startup config or typed into a new,
empty clause, EOS prints the clause with the additive line first, and
r2 receives the same communities as with the additive line first, both
for 7:7 added and deleted and for 7:7 added with 100:1 deleted. Clause
40 is entered delete line first in `configs/r1.cfg` for that reason.

`show ip bgp detail` is collected on both routers: on r1 it has each
route before the map, and on r2 after it.

## Checks

`checks.yaml` checks the BGP session from both sides, the communities of
10.1.0.1/32 in r1's BGP table, that r2 has each of the four routes, and
the communities each arrives with.

## Tests

`validation/routing_policy_matches.json` gives Batfish's
`testRoutePolicies` each route as r1 has it (communities 3:3 and 100:1)
through `RM` out, and expects the communities r2 received, in the order
EOS prints them. The cases for 10.1.0.1 and 10.1.0.4 fail for
batfish/batfish#10945, as do r2's BGP routes for the same two prefixes
in `test_bgp_rib_routes`; both are in `validation/sickbay.yaml`.
