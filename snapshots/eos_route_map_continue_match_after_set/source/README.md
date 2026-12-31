# eos_route_map_continue_match_after_set

Arista cEOS lab for a route-map clause reached by `continue` after an
earlier clause has set an attribute. On EOS, a `match` in the later
clause tests the route as it came into the route-map, and a `set` there
works on the route as the earlier clause left it.

- The `match` does not see the values the earlier clause set (cases 1-4).
- A relative `set metric +N` adds to the MED the earlier clause set, and
  two of them add up (cases 5 and 6). Case 2 shows the same for
  `set community ... additive`.

Batfish differs from EOS on the communities (batfish/batfish#10916) and
on the relative MED (batfish/batfish#10930).
`eos_route_map_continue_set_community` shows `set community` after
`set community`; this lab adds a `match` after a `set`, and relative
values.

Built with cEOS-lab 4.37.1F on x86_64. That release has no relative
local preference: `set local-preference` takes only an absolute value
(0-4294967295), so the relative cases use the MED (`set metric +N`).

## Topology

```
   r1 (AS 65001)                           r2 (AS 65002)
   Et1 10.0.0.0/31 ----------------------- Et1 10.0.0.1/31
   Lo1-Lo7 10.1.0.1-7/32
```

- One eBGP IPv4 session on Ethernet1, with `send-community` on r1.
- r1 redistributes its seven loopback /32s with `RM-CONN`, which sets
  community 3:3, and advertises them to r2 through the outbound
  route-map `RM` (cases 1-4). r2 accepts them through the inbound
  route-map `RM-IN` (cases 5 and 6).
- Each case matches its own prefix in each of its clauses, so one map
  holds all its cases. In cases 1-4 the first clause sets an attribute
  and ends in `continue`; the second matches on that attribute and, if it
  matches, adds community 2:2; a third permits the prefix unchanged when
  the second does not match.
- 10.1.0.7/32 is the control: no clause sets anything on it. It arrives
  at r2 with no MED (MED 0 in r2's table) and community 3:3.

## What the device does

Every route leaves r1's BGP table with community 3:3, an empty AS path
and tag 0, and arrives at r2 with no MED.

| Case | Prefix      | First clause, then `continue` | Clause continued to                                     | At r2                            |
| ---- | ----------- | ----------------------------- | ------------------------------------------------------- | -------------------------------- |
| 1    | 10.1.0.1/32 | `set community 1:1 additive`  | `match community` 1:1, `set community 2:2 additive`     | 1:1 3:3 (no match)               |
| 2    | 10.1.0.2/32 | `set community 1:1`           | `match community` 3:3, `set community 2:2 additive`     | 1:1 2:2 (match)                  |
| 3    | 10.1.0.3/32 | `set as-path prepend 65009`   | `match as-path` `_65009_`, `set community 2:2 additive` | 3:3, path 65001 65009 (no match) |
| 4    | 10.1.0.4/32 | `set tag 200`                 | `match tag 200`, `set community 2:2 additive`           | 3:3 (no match)                   |
| 5    | 10.1.0.5/32 | `set metric 200` (r2, in)     | `set metric +20`                                        | MED 220                          |
| 6    | 10.1.0.6/32 | `set metric +10` (r2, in)     | `set metric +20`                                        | MED 30                           |
| -    | 10.1.0.7/32 | none                          | none                                                    | MED 0, 3:3                       |

In cases 1, 3 and 4 the `match` does not see the value the first clause
set, and in case 2 it still sees 3:3, which the first clause replaced:
the match tests the route as it came into the map. The values the first
clause set are kept all the same (1:1 in cases 1 and 2, the prepended
65009 in case 3), and in cases 5 and 6 the relative MED of the second
clause adds to the first clause's.

`show ip bgp detail` is collected on both routers: on r1 it has each
route before `RM`, and on r2 after `RM-IN`.
`show ip bgp neighbors 10.0.0.0 received-routes detail` on r2 has each
route as it arrived, before `RM-IN`.

## Checks

`checks.yaml` checks the BGP session from both sides, that r2 has each
of the seven routes, and the communities, AS path or MED each arrives
with.

## Tests

`validation/routing_policy_matches.json` gives Batfish's
`testRoutePolicies` each route as the device had it before the map
(r1's `RM` out for cases 1-4, r2's `RM-IN` in for cases 5, 6 and the
control) and expects what the device did. Case 2 fails for
batfish/batfish#10916. Cases 5 and 6 fail for batfish/batfish#10930, as
do the MEDs of 10.1.0.5/32 and 10.1.0.6/32 in r2's main and BGP RIBs.
The expected failures are in `validation/sickbay.yaml`.
