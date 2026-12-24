# junos_bgp_passive

What vJunos-router 25.4R1.12 does with a BGP neighbor configured
`passive`: the router accepts a session the neighbor opens but never
opens one itself. Two passive ends therefore leave the session down.
Batfish does not model `passive` and establishes every compatible
session (batfish/batfish#10671).

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31   eBGP 64501 -- 64502
    r1 ge-0/0/1 -- r3 ge-0/0/0   10.0.13.0/31   eBGP 64501 -- 64503

| Session | r1 side                   | other side                                                     | On the device |
| ------- | ------------------------- | -------------------------------------------------------------- | ------------- |
| r1--r2  | `passive` (group `TO_R2`) | r2: `passive` (under `neighbor 10.0.12.0`)                     | stays down    |
| r1--r3  | `passive` (group `TO_R3`) | r3: active, `system default-address-selection`, lo0 3.3.3.3/32 | Established   |

Every router exports its direct routes (its loopback and its links) to
its neighbors. On the device r2 learns no BGP route, and r1 and r3
learn only each other's routes.

The r1--r2 session stays down by design, so `checks.yaml` has no check
for it. `checks.yaml` checks that the r1--r3 session is Established on
both ends and that each end has the other's loopback.

The r1--r3 session is the control case: a passive end does accept a
session. It also shows which source address r3 uses when it opens a
single-hop eBGP session with `default-address-selection` set and a
loopback address present: `local-address` in
`show/r3/show_bgp_neighbor_|_display_json.txt`. A model of `passive`
that makes r3 the only end that can open the session depends on that
address.

What to read: `show/<node>/show_bgp_neighbor_|_display_json.txt` for
the state of each session, and `show/<node>/show_route_|_display_json.txt`
for the BGP routes each router has.

## Build

Built with `lab_builder` (see `infra/README.md`).
