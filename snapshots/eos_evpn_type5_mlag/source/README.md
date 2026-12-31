# eos_evpn_type5_mlag

Arista cEOS 4.37.1F (x86_64) lab of an EVPN VXLAN fabric with symmetric IRB:
two spines, an MLAG leaf pair that shares a VTEP, and a single leaf. It
compares the EVPN type 5 routes in two VRFs, the type 3 routes of an L2-only
VLAN, and forwarding between the leafs.

## Topology

```
         spine1 (AS 65100)      spine2 (AS 65100)
         eth1 eth2 eth3         eth1 eth2 eth3
           |    |    |            |    |    |
         leaf1 leaf2 leaf3      leaf1 leaf2 leaf3

  leaf1 ---[eth3 peer link]--- leaf2     MLAG, AS 65101, VTEP 10.255.1.1
  leaf3 ---[eth3, VRF RED]--- ce         AS 65103, VTEP 10.255.1.3; ce AS 65200
```

- eBGP underlay on the links, and eBGP EVPN sessions between the Loopback0
  addresses. The spines keep the next hop.
- VRF RED (VNI 50001) and VRF BLUE (VNI 50002) on every leaf, each with a
  loopback, 10.1.0.x/32 and 10.2.0.x/32. Each leaf has its own route
  distinguisher per VRF.
- leaf1 and leaf2 have an iBGP session in each VRF over the peer link. Its
  inbound route map sets origin INCOMPLETE, so that a leaf prefers the path of
  the leaf that has the prefix.
- VLAN 10 has an SVI in VRF RED. VLAN 20 has none.
- `distance bgp` and `maximum-paths` are set only under `router bgp`, not in
  the VRFs.

## What the device does

- **Two paths per spine for a prefix of the pair.** For 10.1.0.1/32, leaf1's
  VRF loopback, leaf3 imports leaf1's route (RD 10.255.0.1:50001, origin IGP)
  and leaf2's (RD 10.255.0.2:50001, origin INCOMPLETE) from each spine. The
  IGP ones are best.
- **ECMP in the VRF** between the two spines, from `maximum-paths` under
  `router bgp`.
- **Distance 20 in the VRFs**, from `distance bgp 20 200 200` under
  `router bgp`, both for EVPN routes and for ce's route.
- **Type 5 routes for paths that are not best.** leaf1 has 10.1.0.3/32 from
  leaf3 over EVPN, which is best, and from leaf2 over iBGP. It originates the
  iBGP path as a type 5 route under its own RD. leaf2 does the same.
- **Type 3 routes for VLAN 20**, as for VLAN 10, with the VTEP address as next
  hop.
- **Forwarding.** ce pings leaf1's loopback, and leaf3 pings leaf2's in both
  VRFs. A ping from VRF RED to an address of VRF BLUE gets no reply. The
  pings were run by hand and their output is not in the lab. Batfish's
  traceroutes agree (`show/connectivity.yaml`).

## Distances set in the VRF

leaf3's running configuration was changed after collecting, to see which
`distance bgp` line applies. These are the distances in VRF RED:

| `router bgp`              | `vrf RED`                 | 10.1.0.1/32 (EVPN) | 10.9.0.1/32 (from ce) |
| ------------------------- | ------------------------- | ------------------ | --------------------- |
| `distance bgp 20 200 200` | not set                   | 20                 | 20                    |
| not set                   | not set                   | 200                | 200                   |
| not set                   | `distance bgp 21 201 201` | 200                | 21                    |
| `distance bgp 20 200 200` | `distance bgp 21 201 201` | 20                 | 21                    |

`no distance bgp` in the VRF is stored as `distance bgp 200 200 200`.

## Differences in Batfish

| Test                   | Difference                                                    | Issue                      |
| ---------------------- | ------------------------------------------------------------- | -------------------------- |
| `test_main_rib_routes` | distance 200 in the VRFs                                      | batfish/batfish#10905      |
| `test_bgp_rib_routes`  | leaf3 has the INCOMPLETE path for 10.1.0.1/32 and 10.2.0.1/32 | batfish/batfish#10903      |
| `test_bgp_rib_routes`  | one path on leaf3 instead of ECMP                             | batfish/batfish#10906      |
| `test_evpn_rib_routes` | no type 3 routes for VLAN 20                                  | batfish/batfish#10904      |
| `test_evpn_rib_routes` | next hop of type 3 routes                                     | batfish/lab-validation#328 |
| `test_evpn_rib_routes` | no type 5 routes for iBGP paths that are not best             | batfish/lab-validation#404 |

`test_vxlan_vni_properties` passes for VLAN 20 although its type 3 routes are
missing, because Batfish adds the VTEP of any type 3 route to every VNI
(batfish/batfish#10846).

Which of two paths survives in batfish/batfish#10903 depends on the order in
which they arrive. If the prefixes in that entry change without a fix, that is
why.
