# junos_resolution_rib_bgp_next_hop

What Junos does with `routing-options resolution rib inet.0 import <policy>`
when it resolves BGP protocol next hops, in two situations that
`snapshots/juniper_resolution` does not cover:

1. The policy rejects the longest-prefix match of a next hop but accepts a
   shorter route that covers it. Does the device resolve through the
   shorter route, or hide the route?
2. No term of the policy matches the route that covers a next hop (the
   policy has no final term). Can that route be used for resolution?

batfish/batfish#10657 applies the resolution policy to BGP next hops and
depends on these answers.

## Topology

Two vJunos-router nodes, both in AS 65002:

```text
  r1 ge-0/0/0 ---- 10.2.0.0/31  (r1 .0, r2 .1)  iBGP ---- ge-0/0/0 r2
  r1 ge-0/0/1 ---- 10.40.0.0/26 (r1 .1, r2 .2)  none ---- ge-0/0/1 r2
```

r2 advertises static discard routes 10.100.1.0/24 through 10.100.6.0/24
to r1. r1 is the router under test.

## r1

Resolution policy `respol`: term `accept24` accepts /24 routes, term
`reject25` rejects /25 and /31 routes. There is no final term, so a /26
matches no term.

Static resolvers, each with next hop 10.2.0.1 (connected, not
`resolve`): 10.30.0.0/24, 10.30.0.128/25, 10.31.0.0/25, 10.32.0.0/26.
Static 10.50.1.0/32 next-hop 10.30.0.129 `resolve` is the static-route
form of case 2.

BGP import policy `bgpimport` accepts everything and rewrites the next hop
of each prefix:

| Case                          | Prefix        | Next hop    | Longest match on r1                           |
| ----------------------------- | ------------- | ----------- | --------------------------------------------- |
| 1 control, accepted           | 10.100.1.0/24 | 10.30.0.5   | static /24, accepted                          |
| 2 fallback                    | 10.100.2.0/24 | 10.30.0.129 | static /25 rejected; /24 covering it accepted |
| 2s fallback, static           | 10.50.1.0/32  | 10.30.0.129 | same                                          |
| 3 control, rejected           | 10.100.3.0/24 | 10.31.0.5   | static /25 rejected, nothing shorter          |
| 4 no term matches, static     | 10.100.4.0/24 | 10.32.0.5   | static /26                                    |
| 5 no term matches, connected  | 10.100.5.0/24 | 10.40.0.2   | connected /26                                 |
| 6 control, rejected connected | 10.100.6.0/24 | 10.2.0.1    | connected /31, rejected                       |

No default route, and no other route in inet.0, covers these next hops.

## What the device did

On vJunos-router 25.4R1.12, r1 installed cases 1, 2, 2s, 4 and 5 and hid
cases 3 and 6 (`Next hop type: Unusable`, `ResolvState: PnhUnresolv`).

1. Fallback. When the policy rejects the longest match, Junos resolves
   through the next longest route the policy accepts. 10.100.2.0/24 and
   10.50.1.0/32 (next hop 10.30.0.129) are installed and resolve through
   10.30.0.0/24, not 10.30.0.128/25. A route is hidden only when no
   covering route is accepted (case 3, case 6).
2. No term matches. A route that matches no term of the resolution policy
   can resolve next hops: the policy's default is accept. 10.100.4.0/24
   resolves through static 10.32.0.0/26 and 10.100.5.0/24 through connected
   10.40.0.0/26.

Unlike static routes, a BGP next hop on a connected subnet is subject to
the policy: 10.100.6.0/24, next hop 10.2.0.1 on connected 10.2.0.0/31,
is hidden because the /31 is rejected.

`show/r1/` also holds `show route hidden extensive`, and
`show route <prefix> extensive` for each case prefix, which give the
protocol next hop, the indirect next hop and the route that resolved it.
