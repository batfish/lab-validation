# eos_evpn_vrf_bgp_distance

Arista cEOS 4.37.1F (x86_64) lab of the distance EOS gives the BGP routes of a
VRF, EVPN type 5 routes among them, when `distance bgp 20 200 200` is set
under `router bgp` and not in the VRF (batfish/batfish#10905). Three leafs are
configured in three styles, those of the merged labs
`eos_evpn_l3_design_guide_vlan_based`, `eos_evpn_l3_design_guide` and
`eos_evpn_type5_mlag`, to tell whether the style decides the distance.

## Topology

```
                spine (AS 65100)
             eth1    eth2    eth3
              |       |       |
            leaf1   leaf2   leaf3
          (65101)  (65102)  (65103)
             |
    eth3, VRF RED
             |
            ce (AS 65200)
```

- eBGP underlay on the links, and eBGP EVPN sessions between the Loopback0
  addresses. The spine keeps the next hop of EVPN routes.
- Each leaf has VRF RED (L3 VNI 50001) with a loopback (10.1.0.N/32) and one
  VLAN SVI (VLAN 1N, 10.1.1N.0/24), and `redistribute connected` in the VRF.
  So each leaf receives type 5 routes for the other two leafs' loopbacks and
  subnets.
- ce is an eBGP neighbor of leaf1 in VRF RED and advertises 10.9.0.1/32.
  leaf1 advertises it, and the leaf1-ce subnet 10.3.0.0/31, to leaf2 and
  leaf3 as type 5 routes.
- All four BGP speakers of the fabric have `service routing protocols model
multi-agent` and `distance bgp 20 200 200` under `router bgp`. No VRF sets
  a distance of its own.

How the leafs differ:

| Leaf  | Style of                              | IPv4 unicast default          | MAC-VRF             | VRF route targets                      | Neighbor in VRF RED |
| ----- | ------------------------------------- | ----------------------------- | ------------------- | -------------------------------------- | ------------------- |
| leaf1 | `eos_evpn_l3_design_guide_vlan_based` | `no bgp default ipv4-unicast` | `vlan 11`           | `route-target import 50001:50001`      | ce                  |
| leaf2 | `eos_evpn_l3_design_guide`            | `no bgp default ipv4-unicast` | `vlan-aware-bundle` | `route-target import 50001:50001`      | none                |
| leaf3 | `eos_evpn_type5_mlag`                 | on                            | `vlan 13`           | `route-target import evpn 50001:50001` | none                |

leaf1 and leaf2 activate their peer groups per address family and use
`send-community`; leaf3 uses `send-community extended`. EOS 4.37.1F accepts
the route targets without the `evpn` keyword and keeps them so in the running
configuration.

With `no bgp default ipv4-unicast`, EOS leaves leaf1's neighbor ce Idle ("Peer
is not activated in any address-family mode") unless the VRF activates it, so
leaf1 has `address-family ipv4` / `neighbor 10.3.0.1 activate` under
`vrf RED`.

## What the device does

Every BGP route in VRF RED is at distance 20 on all three leafs: the EVPN
routes on each leaf and, on leaf1, the route from ce (`show ip route vrf RED`,
`[20/0]`; `preference: 20` in `show ip route vrf all | json`). The style of the
configuration makes no difference on this release.

The same configurations on cEOS-lab 4.36.0.1F give 20 for the same routes on
all three leafs too. That run is not collected here.

## Differences in Batfish

| Test                        | Difference                                                        | Issue                      |
| --------------------------- | ----------------------------------------------------------------- | -------------------------- |
| `test_main_rib_routes`      | distance 200 for the BGP routes of VRF RED on leaf1, leaf2, leaf3 | batfish/batfish#10905      |
| `test_evpn_rib_routes`      | next hop of type 3 routes is the peering address, not the VTEP    | batfish/lab-validation#328 |
| `test_vxlan_vni_properties` | flood list of each leaf's L2 VNI has the other leafs' VTEPs       | batfish/batfish#10846      |

Each leaf's L2 VNI (10011, 10012, 10013) is on that leaf only, so EOS floods
it to no remote VTEP. Batfish adds the VTEP of every type 3 route it receives
to every VNI.
