# junos_evpn_type5_vrf_import_chain

What Junos does with a routing instance that has more than one
`vrf-import` policy, when the instance imports EVPN type 5 (IP prefix)
routes, for batfish/batfish#10978.

## Topology

Two vJunos-switch nodes, `pe1` and `pe2`, joined by one link
(10.0.12.0/31). Each reaches the other's loopback (the VTEP source,
`lo0.0`) by a static route, and they run an iBGP session (AS 65000)
between the loopbacks with `family evpn signaling` only.

`pe1` has three routing instances with `protocols evpn ip-prefix-routes`
(VXLAN). Each originates a type 5 route for a static discard route, with
the route target of its `vrf-target` (no `vrf-export` policy):

| Instance | `vrf-target`      | Prefix      |
| -------- | ----------------- | ----------- |
| T22      | `target:65000:22` | 10.2.1.0/24 |
| T4       | `target:65000:4`  | 10.4.1.0/24 |
| T9       | `target:65000:9`  | 10.9.1.0/24 |

`pe2` originates nothing. Two of its instances import the routes through
two `vrf-import` policies, in the two orders:

| Instance | `vrf-import`             |
| -------- | ------------------------ |
| R        | `[ IMPORT-22 IMPORT-4 ]` |
| S        | `[ IMPORT-4 IMPORT-22 ]` |

`IMPORT-22` has one term, which accepts a route with `target:65000:22`;
`IMPORT-4` one, which accepts a route with `target:65000:4`. Neither has a
final term, so a route that one does not match is evaluated by the next
policy of the chain, and a route that no policy matches gets the default
action of `vrf-import`, reject. Both instances also have
`vrf-target target:65000:99`, which no route carries.

## What the device does

Junos evaluates the `vrf-import` policies as a chain. See the collected
`show route | display json` of `pe2`:

- R and S each hold 10.2.1.0/24 and 10.4.1.0/24, whichever of their
  policies accepts it.
- Neither holds 10.9.1.0/24, which no policy matches. Since no instance of
  `pe2` imports it, `pe2` does not keep it in `bgp.evpn.0` either.

`pe2`'s collected `show route table bgp.evpn.0 extensive | display json`
lists the route target of each route it received.

## Checks

`checks.yaml` waits for the EVPN session and for the four routes that `pe2`
imports. The absence of 10.9.1.0/24 is not checked: an absent route does
not tell that the lab has converged.
