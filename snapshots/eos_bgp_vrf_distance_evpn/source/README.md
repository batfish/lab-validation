# eos_bgp_vrf_distance_evpn

Arista cEOS 4.37.1F (x86_64) lab of the distance EOS gives the BGP routes of a
VRF that has its own `distance bgp` (batfish/batfish#10922): the EVPN type 5
routes imported into the VRF, and the route from the VRF's own eBGP neighbor.
leaf1 also sets `distance bgp` under `router bgp`; leaf2 does not.

## Topology

```
  ce1 ---- leaf1 ======== leaf2 ---- ce2
 65201    65101  eth1    65102      65202
      eth2      (EVPN)       eth2
   (VRF RED)                (VRF RED)
```

- leaf1 and leaf2 have an eBGP underlay session on their link (10.0.1.0/31)
  that advertises their Loopback0 and Loopback1, and an eBGP EVPN session
  between their Loopback0 addresses. Loopback1 is the VTEP.
- Each leaf has VRF RED (L3 VNI 50001, `route-target import/export evpn
50001:50001`) with a loopback (10.1.0.N/32), `redistribute connected`, and
  an eBGP neighbor ceN on Ethernet2 (10.3.0.0/31, 10.3.0.2/31). ceN
  advertises its loopback 10.9.0.N/32.
- So each leaf has in VRF RED one route from its ce and three EVPN type 5
  routes from the other leaf: its VRF loopback, its leaf-ce subnet and its
  ce's loopback.

| Leaf  | `distance bgp` under `router bgp` | `distance bgp` in `vrf RED` |
| ----- | --------------------------------- | --------------------------- |
| leaf1 | `20 200 200`                      | `21 201 201`                |
| leaf2 | not set                           | `21 201 201`                |

## What the device does

The VRF's `distance bgp` applies only to the routes from the VRF's own
neighbor. The EVPN routes imported into the VRF keep the distance under
`router bgp` (`show ip route vrf RED`, also `preference` in
`show ip route vrf all | json`):

| Leaf  | EVPN routes in VRF RED | route from ce (10.9.0.N/32) |
| ----- | ---------------------- | --------------------------- |
| leaf1 | 20                     | 21                          |
| leaf2 | 200 (EOS's default)    | 21                          |

The same results came from four deployments of the lab, and after clearing
the BGP sessions, flapping the links, and bringing the ce sessions up before
the EVPN session.

## Differences in Batfish

| Test                   | Difference                                                           | Issue                 |
| ---------------------- | -------------------------------------------------------------------- | --------------------- |
| `test_main_rib_routes` | distance 21, the VRF's, for the EVPN routes of VRF RED on both leafs | batfish/batfish#10922 |

Batfish gives the routes from ce1 and ce2 21, as EOS does.
