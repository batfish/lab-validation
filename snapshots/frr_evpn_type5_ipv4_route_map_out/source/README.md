# frr_evpn_type5_ipv4_route_map_out

Tests that an FRR neighbor's outbound route-map under `address-family ipv4
unicast` filters only what is sent to that neighbor in IPv4 unicast, and not
the EVPN routes sent to it in `address-family l2vpn evpn`
(batfish/batfish#10969). FRR applies a neighbor's route-maps per address
family.

## Topology

Two containerlab `frr` nodes (FRR 10.7.1), each a VXLAN EVPN leaf, joined by
one eBGP session that carries IPv4 unicast and L2VPN EVPN.

| Node | AS    | eth1         | lo                                        |
| ---- | ----- | ------------ | ----------------------------------------- |
| r1   | 65101 | 10.0.12.0/31 | 10.255.0.1 (VTEP), 10.255.1.1, 10.255.2.1 |
| r2   | 65102 | 10.0.12.1/31 | 10.255.0.2 (VTEP)                         |

Both leaves have L2 VNI 10100 and VRF BLUE with L3 VNI 104001 and `advertise
ipv4 unicast` under the VRF's `address-family l2vpn evpn`. The topology's
`exec` lines create the VRF and, as on Cumulus Linux, a VLAN-aware bridge
named `bridge` with the VXLAN devices `vxlan10100` (VLAN 100) and
`vxlan104001` (VLAN 4001) and the SVI `vlan4001`. FRR's running config does
not print these, so `checks.yaml` collects `ip -d -j link show` and
`bridge -j vlan show`, and the snapshot's interfaces section declares what
they print. Each VRF's prefix is a static blackhole route, redistributed
into the VRF's BGP instance: 192.0.2.0/26 on r1, 198.51.100.0/26 on r2.

r1 announces 10.255.1.1/32 and 10.255.2.1/32 with `network` in IPv4
unicast, and sends them to r2 through `neighbor 10.0.12.1 route-map
LOOPBACKS out`, which permits only 10.255.1.1/32. The neighbor has no
route-map in L2VPN EVPN. r1 does not announce its VTEP 10.255.0.1 in BGP:
r2 reaches it by a static route. So the network of r1's type-3 route,
r1's VTEP 10.255.0.1/32, is one that LOOPBACKS does not permit, as is the
network of its type-5 route, 192.0.2.0/26. r2 has no route-map and
announces its VTEP 10.255.0.2/32 in IPv4 unicast.

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format, the only form in which Batfish reads FRR
outside SONiC.

## Results

- LOOPBACKS filters IPv4 unicast: r1 advertises only 10.255.1.1/32 to r2
  (`show/r1/vtysh_-c_'show_bgp_ipv4_unicast_neighbors_10.0.12.1_advertised-routes'.txt`),
  and r2 has no route to 10.255.2.1/32.
- LOOPBACKS does not filter L2VPN EVPN: r1 advertises to r2 its type-3
  route for VNI 10100 (`[3]:[0]:[32]:[10.255.0.1]`) and its type-5 route
  for 192.0.2.0/26
  (`show/r1/vtysh_-c_'show_bgp_l2vpn_evpn_neighbors_10.0.12.1_advertised-routes'.txt`).
  r2 has both
  (`show/r2/vtysh_-c_'show_bgp_l2vpn_evpn_route_type_multicast'.txt`,
  `show/r2/vtysh_-c_'show_bgp_l2vpn_evpn_route_type_prefix'.txt`), and
  imports 192.0.2.0/26 into BLUE via r1's VTEP, onlink through `vlan4001`.
- r1 has r2's type-3 route, with r2's VTEP 10.255.0.2 as next hop, and
  imports r2's 198.51.100.0/26 into BLUE.
- The number after the colon of an automatic route distinguisher is an
  index that FRR assigns when it boots, and it changes from one boot to
  the next.

Every session in the lab is meant to come up; `checks.yaml` checks each
session and each route the lab is about.
