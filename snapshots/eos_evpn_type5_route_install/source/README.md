# eos_evpn_type5_route_install

Arista cEOS EVPN lab: one leaf learns a prefix in a VRF from an eBGP
neighbor that does not run EVPN, sends it as an EVPN Type-5 (IP prefix)
route through an eBGP spine, and a second leaf, which has no BGP neighbor
in that VRF, installs it in the VRF's route table.

Reference: batfish/batfish#8832, where Batfish put such a route in the
receiving leaf's EVPN RIB but not in its VRF route table, and the routes
in that EVPN RIB carried no route target.

## Topology

```
                     spine (AS 64699, Lo0 10.250.154.254)
                    /                                   \
   leaf1 (AS 64603)                                  leaf2 (AS 64604)
   VTEP Lo1 10.250.152.5                             VTEP Lo1 10.250.152.7
   vrf PROD, L3VNI 10000                             vrf PROD, L3VNI 10000
        |  eBGP in vrf PROD
   xcon (AS 64606), no EVPN, announces 115.103.155.156/32
```

- The spine carries the IPv4 underlay (eBGP on the point-to-point links)
  and is the EVPN route server for both leaves: eBGP multihop over
  Loopback0, `next-hop-unchanged`, no VRF and no VTEP of its own.
- Every EVPN session sends extended communities with `send-community
extended` alone, not plain `send-community`, as in the issue's network.
- Both leaves' VRF PROD has `rd`, `route-target import evpn 10000:10000`,
  `route-target export evpn 10000:10000` and `redistribute connected`.
  Only leaf1 has a BGP neighbor in PROD (xcon).
- Each leaf's Loopback1, the VTEP source, also has the secondary address
  10.250.152.254/32, the same on both leaves, as in the issue's network.

## What the device does

- leaf1 learns 115.103.155.156/32 in PROD from xcon (AS path 64606) and
  advertises it, with PROD's connected routes, as Type-5 routes with RD
  10.250.154.5:10000, route target 10000:10000, VNI 10000 and next hop
  10.250.152.5: Loopback1's primary address, not the secondary.
- The spine passes them on with the next hop and the route target
  unchanged.
- leaf2 installs 115.103.155.156/32 in PROD as an eBGP route via VTEP
  10.250.152.5, VNI 10000 (`show/leaf2/show_ip_route_vrf_all_|_json.txt`),
  and its EVPN table holds the Type-5 route with
  `Route-Target-AS:10000:10000` (`show/leaf2/show_bgp_evpn_|_json.txt`).
- The tenant loopbacks 10.250.153.53/32 (leaf1) and 10.250.153.54/32
  (leaf2) cross the same way in both directions.

## What the tests compare

`test_main_rib_routes` for leaf2 is the test of the behavior
batfish/batfish#8832 reported: the VRF PROD route to 115.103.155.156/32
via leaf1's VTEP. `test_evpn_rib_routes` for leaf2 compares the Type-5
routes with their route targets. Both pass against Batfish.

leaf1's tests show a different gap, recorded in
`validation/sickbay.yaml`: in Batfish, leaf1 advertises the Type-5 route
for 115.103.155.156/32 (the spine and leaf2 have it) but has the prefix
in neither its PROD route table nor its EVPN RIB, while the device keeps
it in PROD via xcon (`show/leaf1/show_ip_route_vrf_all_|_json.txt`) and
as a local Type-5 route with RD 10.250.154.5:10000
(`show/leaf1/show_bgp_evpn_|_json.txt`). PROD both imports and exports
route target 10000:10000.

## Checks

`checks.yaml` checks the IPv4 underlay sessions, the VRF PROD session
between xcon and leaf1, the VTEP addresses in each leaf's default table,
and the Type-5 routes installed in PROD on both leaves. The EVPN sessions
over Loopback0 have no check of their own: on EOS `bgp_peer_established`
reads `show ip bgp summary`, which lists only IPv4 peers. The Type-5
routes that each leaf installs from the other show that both are up.
Every session in the lab is meant to come up.
