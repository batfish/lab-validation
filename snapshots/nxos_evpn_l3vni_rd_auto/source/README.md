# nxos_evpn_l3vni_rd_auto — NX-OS auto RD of the first user VRF

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs in an iBGP `l2vpn evpn` session. Each
has one user VRF, `TENANT`, with L3 VNI 50999 (on VLAN 999), `rd auto` and
auto route targets. Each redistributes its VRF loopback into BGP, so it
originates an EVPN Type 5 route for it.

```
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 lo1: 10.100.0.1/32 (VRF TENANT)         lo1: 10.100.0.2/32 (VRF TENANT)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

## What this lab is for

[batfish/batfish#10740](https://github.com/batfish/batfish/issues/10740):
NX-OS derives a VRF's `rd auto` from the router ID and the VRF's ID. On
NX-OS 10.3 the VRFs `default` (1) and `management` (2) are joined by a
built-in VRF `egress-loadbalance-resolution-` with ID 3, so the first
user-configured VRF gets ID 4 (`show/<node>/show_vrf.txt`). The Type 5 route
of each VTEP is listed under RD `<router-id>:4`
(`show/<node>/show_bgp_l2vpn_evpn.txt`). On NX-OS 9.x, which has no such
built-in VRF, the first user VRF has ID 3 (see the lab `nxos_evpn_l3vni`).

`test_evpn_rib_routes` compares each node's EVPN table with Batfish's EVPN
RIB, and a route matches only if its RD matches. Batfish gives each Type 5
route RD `<router-id>:3`, so the test fails on both nodes.

`test_vxlan_l3_vnis` compares the L3 VNIs that `show nve vni` lists as Up
with Batfish's `vxlanVniProperties`. That question reports only L2 VNIs, so
VNI 50999 is missing from it, although Batfish forwards VRF `TENANT` traffic
over it.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback, for the
BGP session on both sides, and for each VTEP to install the other's VRF
loopback in `TENANT`, which it learns only from the other's Type 5 route.
The `ipv4 unicast` address family carries no route: it is configured so that
`show ip bgp summary`, which the checks read, lists the session.
