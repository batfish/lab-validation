# junos_evpn_type5_vrf_export

What Junos does with a routing instance's `vrf-export` policy when the
instance originates EVPN type 5 (IP prefix) routes, for
batfish/batfish#10959.

## Topology

Two vJunos-switch nodes, `pe1` and `pe2`, joined by one link
(10.0.12.0/31). Each reaches the other's loopback (the VTEP source,
`lo0.0`) by a static route, and they run an iBGP session (AS 65000)
between the loopbacks with `family evpn signaling` only.

`pe1` has four routing instances with `protocols evpn ip-prefix-routes`
(VXLAN). Each originates type 5 routes for its static discard routes, and
each has a `vrf-export` policy:

| Instance | `vrf-target`        | `vrf-export` policy                                         | Prefixes                 |
| -------- | ------------------- | ----------------------------------------------------------- | ------------------------ |
| T1       | `target:65000:1`    | rejects 10.1.2.0/24, adds `target:65000:1` to the rest      | 10.1.1.0/24, 10.1.2.0/24 |
| T2       | `target:65000:2`    | adds `target:65000:22` and `65000:100` (not the vrf-target) | 10.2.1.0/24              |
| T3       | `target:65000:3`    | accepts, adds no community                                  | 10.3.1.0/24              |
| T4       | none (`vrf-import`) | adds `target:65000:4`                                       | 10.4.1.0/24              |

`pe2` originates nothing. It has one instance per community `pe1` might
attach, and which of them holds a route shows what `pe1` attached to it:

| Instance | imports                                                   |
| -------- | --------------------------------------------------------- |
| R1       | `target:65000:1`                                          |
| R2       | `target:65000:2`                                          |
| R22      | `target:65000:22`                                         |
| R3       | `target:65000:3`                                          |
| R4       | `target:65000:4`                                          |
| C100     | `target:65000:22` and `65000:100`, both (by `vrf-import`) |

## What the device does

See the lab's collected `show/` files; in short, on Junos `vrf-export`
decides which type 5 routes are advertised and which communities they
carry:

- 10.1.2.0/24, which T1's policy rejects, is not in `pe1`'s `bgp.evpn.0`
  and never reaches `pe2`.
- T2's route carries `target:65000:22` and `65000:100`, the communities
  its policy adds, and not `target:65000:2` of its `vrf-target`: it is in
  R22 and C100 on `pe2`, not in R2.
- T3's route carries no route target, so no instance of `pe2` imports it.
- T4, which has no `vrf-target`, advertises its route with
  `target:65000:4`, which R4 imports.

The collected `show route table bgp.evpn.0 extensive | display json` of
both nodes, and `pe2`'s `show route receive-protocol bgp 10.255.0.1 table
bgp.evpn.0 extensive | display json`, list the communities of each route.

## Checks

`checks.yaml` waits for the EVPN session and for the routes that `pe2`
imports. The routes that must be absent are not checked: an absent route
does not tell that the lab has converged.
