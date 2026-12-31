# eos_route_map_continue_set_community

Arista cEOS lab for `set community` in a route-map clause that ends in
`continue`, followed by another `set community` in the clause it
continues to. It shows that EOS keeps what the first clause set: the
second clause works on the communities as the first left them, not on
those the route came in with (batfish/batfish#10916).

The form of the map in the issue, as `r1` has it for 10.1.0.1/32:

```
route-map RM permit 10
   match ip address prefix-list PL1
   set community 1:1
   continue 20
!
route-map RM permit 20
   match ip address prefix-list PL1
   set community 2:2 additive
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
  community 3:3, and advertises them to r2 through the outbound
  route-map `RM`. Each prefix takes its own pair of clauses (a
  prefix-list in each), so one map holds all four cases.
- r2 has no policy and keeps the communities the routes arrive with.

## What the device does

Every route leaves r1's BGP table with community 3:3.

| Prefix      | Clauses of `RM` it takes                                                        | Communities at r2 |
| ----------- | ------------------------------------------------------------------------------- | ----------------- |
| 10.1.0.1/32 | 10 `set community 1:1`, `continue 20`; 20 `set community 2:2 additive`          | 1:1, 2:2          |
| 10.1.0.2/32 | 30 `set community 1:1 additive`, `continue 40`; 40 `set community 2:2 additive` | 1:1, 2:2, 3:3     |
| 10.1.0.3/32 | 50 `set community 1:1 additive`, `continue 60`; 60 `set community 2:2`          | 2:2               |
| 10.1.0.4/32 | 70 `set community 1:1 additive` (no `continue`)                                 | 1:1, 3:3          |

An `additive` line in the later clause adds to the communities the
earlier clause left (10.1.0.1, 10.1.0.2), and a line without it
replaces them all (10.1.0.3). 10.1.0.4 shows a single clause.

`show ip bgp detail` is collected on both routers: on r1 it has each
route before the map, and on r2 after it.

## Checks

`checks.yaml` checks the BGP session from both sides, that r2 has each
of the four routes, and the communities each arrives with.

## Tests

`validation/routing_policy_matches.json` gives Batfish's
`testRoutePolicies` each route as r1 has it (community 3:3) through `RM`
out, and expects the communities r2 received. The cases for 10.1.0.1
and 10.1.0.2 fail for batfish/batfish#10916 and are in
`validation/sickbay.yaml`.
