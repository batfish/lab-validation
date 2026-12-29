# junos_resolution_rib_prefix_length

What Junos does with a resolution RIB import policy that lets only /32
routes resolve next hops, the policy of batfish/batfish#4297. Junos
hides iBGP and static `resolve` routes whose next hop is covered only
by a /20, and installs a route from a directly connected eBGP peer
although the policy rejects the connected /31 that covers its next hop.
Batfish drops that eBGP route.

The policy:

```text
set routing-options resolution rib inet.0 import LIMIT-NH-RECURSION
set policy-options policy-statement LIMIT-NH-RECURSION term ACCEPT-IPV4-SLASH-32 from route-filter 0.0.0.0/0 prefix-length-range /32-/32
set policy-options policy-statement LIMIT-NH-RECURSION term ACCEPT-IPV4-SLASH-32 then accept
set policy-options policy-statement LIMIT-NH-RECURSION term REJECT-ALL then reject
```

The next hops are learned over OSPF, as /32 loopbacks and as a /20
external route that covers more addresses, and the routes that use them
are iBGP routes, static routes with `resolve`, and an eBGP route from a
directly connected peer.

## Topology

Three vJunos-router nodes:

```text
  r1 ge-0/0/0 ---- 10.12.0.0/31 (r1 .0, r2 .1)  OSPF area 0, iBGP lo0-lo0 (AS 65001) ---- ge-0/0/0 r2
  r1 ge-0/0/1 ---- 10.13.0.0/31 (r1 .0, r3 .1)  eBGP, AS 65001 - AS 65003         ---- ge-0/0/0 r3
```

r1 is the router under test and the only one with a resolution policy.

- r2 (AS 65001) has lo0 addresses 10.0.0.2/32 and 10.20.0.1/32, both in
  OSPF, and exports a static discard 10.20.0.0/20 into OSPF as an external
  route. It advertises 10.100.1.0/24, 10.100.2.0/24 and 10.100.3.0/24 to
  r1 over iBGP between loopbacks.
- r3 (AS 65003) advertises 10.130.1.0/24 to r1 over single-hop eBGP.

So r1's inet.0 has, for the next hops below, OSPF /32s 10.0.0.2/32 and
10.20.0.1/32, the OSPF external 10.20.0.0/20, and connected 10.12.0.0/31
and 10.13.0.0/31. Nothing else (no default route) covers them.

## Cases on r1

| Case | Route                | Next hop  | Longest match on r1              | Device    |
| ---- | -------------------- | --------- | -------------------------------- | --------- |
| 1    | iBGP 10.100.1.0/24   | 10.0.0.2  | OSPF 10.0.0.2/32, accepted       | installed |
| 2    | iBGP 10.100.2.0/24   | 10.20.0.1 | OSPF 10.20.0.1/32, accepted      | installed |
| 3    | iBGP 10.100.3.0/24   | 10.20.0.5 | OSPF 10.20.0.0/20, rejected      | hidden    |
| 4    | static 10.110.1.0/24 | 10.20.0.1 | OSPF 10.20.0.1/32, accepted      | installed |
| 5    | static 10.110.2.0/24 | 10.20.0.5 | OSPF 10.20.0.0/20, rejected      | hidden    |
| 6    | eBGP 10.130.1.0/24   | 10.13.0.1 | connected 10.13.0.0/31, rejected | installed |

The next hops of cases 2 and 3 are set by r1's iBGP import policy
`IBGP-IN`; case 1 keeps r2's loopback. The statics of cases 4 and 5 have
`resolve`.

## What the device did

On vJunos-router 25.4R1.12:

- The /20 itself stays active in inet.0 (and is what a longest-prefix
  match of 10.20.0.5 returns). The resolution policy only decides which
  routes may resolve another route's next hop; it removes nothing from
  inet.0.
- Routes whose next hop is covered by a /32 (cases 1, 2, 4) are installed.
- Routes whose next hop is covered only by the /20 (cases 3, 5) are
  hidden: `Next hop type: Unusable`, `ResolvState: PnhUnresolv`.
- The eBGP route from the directly connected peer (case 6) is installed
  with a direct `Router` next hop, although the policy rejects the
  connected /31 that covers its next hop. The next hop of a single-hop
  eBGP route is not resolved through the resolution RIB. (An iBGP route
  whose next hop is on a connected subnet the policy rejects is hidden:
  see `snapshots/juniper_resolution`.)

The result was the same on each bring-up and after clearing the BGP
sessions and taking the OSPF adjacency and both BGP sessions down and up
again in the other order.
