# eos_route_map_set_extcommunity_rt

Arista cEOS lab for `set extcommunity rt` in a route-map, applied to the
EVPN Type-5 routes a leaf advertises to its EVPN neighbor. It shows what
four forms of the line do to a route's route targets: replace, replace
with two, `additive`, and `delete`. Batfish does not apply the line.

The first form, as `leaf1` has it:

```
route-map RT-OUT permit 10
   match community C1
   set extcommunity rt 20:20
!
router bgp 65101
   address-family evpn
      neighbor 10.255.0.2 route-map RT-OUT out
```

Built with cEOS-lab 4.37.1F on x86_64.

## Topology

```
   leaf1 (AS 65101)                        leaf2 (AS 65102)
   Lo0 10.255.0.1 (EVPN peering)           Lo0 10.255.0.2 (EVPN peering)
   Lo1 10.254.0.1 (VTEP)                   Lo1 10.254.0.2 (VTEP)
   Et1 10.0.0.0/31 ----------------------- Et1 10.0.0.1/31

   vrfs V1-V5                              vrf RT1  imports 1:1
     Lo1<n> 10.1.0.<n>/32                  vrf RT2  imports 2:2
     export RT 1:1, 2:2                    vrf RT20 imports 20:20
                                           vrf RT30 imports 30:30
```

- eBGP IPv4 on Ethernet1 carries the underlay (Loopback0 and Loopback1).
- eBGP EVPN between the Loopback0 addresses (multihop) carries the
  Type-5 routes, with `send-community`.
- Each of leaf1's VRFs V1-V5 redistributes one connected /32, 10.1.0.<n>,
  with a route-map that sets the standard community 100:<n> as a marker,
  and exports it with route targets 1:1 and 2:2.
- leaf1's outbound EVPN route-map `RT-OUT` matches the marker with
  `match community C<n>` and applies one form of the line per VRF.
  It matches on the marker and not on the prefix: on EOS 4.37.1F a
  `match ip address prefix-list` clause in this outbound map does not
  match the Type-5 routes, so no entry with one applies.
- Each of leaf2's VRFs imports one route target, so the VRFs in which
  leaf2 installs a route show the route targets it arrived with. Each
  has a loopback of its own (10.2.0.<n>): on EOS a VRF with no interface
  imports no EVPN routes.

## What the device does

| Prefix (leaf1 VRF) | Line in `RT-OUT`                     | Route targets at leaf2 | Installed in leaf2 VRFs |
| ------------------ | ------------------------------------ | ---------------------- | ----------------------- |
| 10.1.0.1/32 (V1)   | `set extcommunity rt 20:20`          | 20:20                  | RT20                    |
| 10.1.0.2/32 (V2)   | `set extcommunity rt 20:20 rt 30:30` | 20:20, 30:30           | RT20, RT30              |
| 10.1.0.3/32 (V3)   | `set extcommunity rt 20:20 additive` | 1:1, 2:2, 20:20        | RT1, RT2, RT20          |
| 10.1.0.4/32 (V4)   | `set extcommunity rt 1:1 delete`     | 2:2                    | RT2                     |
| 10.1.0.5/32 (V5)   | none (catch-all `permit 50`)         | 1:1, 2:2               | RT1, RT2                |

Without `additive` or `delete`, the line replaces every route target the
route had. With `additive` it adds to them, and with `delete` it removes
only the one it names. The standard community 100:<n> and the other
extended communities (VXLAN encapsulation, router MAC) stay in every
case.

`show bgp evpn route-type ip-prefix ipv4 detail` is collected on both
leaves: on leaf1 it has the route targets each route is exported with,
before the map, and on leaf2 the ones it arrived with.

## Checks

`checks.yaml` checks the underlay and EVPN sessions, the VTEP routes, each
VRF of leaf2 that a Type-5 route must be installed in, and some in which
it must not be.

## Tests

- `test_main_rib_routes` and `test_bgp_rib_routes` on leaf2 compare the
  VRFs each Type-5 route is installed in.
- `validation/routing_policy_matches.json` gives Batfish's
  `testRoutePolicies` each route as leaf1 exports it (route targets 1:1
  and 2:2, community 100:<n>) through `RT-OUT` and expects the
  communities leaf2 received.

Batfish does not apply `set extcommunity rt` (batfish/batfish#10907): it
leaves the route targets as they are, so it installs 10.1.0.1-4/32 by
1:1 and 2:2 and none of them in RT20 or RT30. It also reports the forms
with two route targets, `additive` and `delete` as unrecognized syntax.
`validation/sickbay.yaml` lists these failures.
