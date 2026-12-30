# nxos_bgp_vrf_evpn_rt_ibgp — NX-OS iBGP inside an L3 VNI VRF with EVPN route targets

Two Cisco N9Kv (NX-OS 10.3(9)) switches in AS 65102. Each has two VRFs, both
with an L3 VNI on the NVE, and in each VRF an iBGP session to the other switch
over a link in that VRF. Each switch redistributes its connected routes,
among them one loopback per VRF, into BGP in each VRF. There is no `l2vpn
evpn` session: the switches exchange VRF routes only over the iBGP sessions
inside the VRFs.

```
   nx1 ---[Ethernet1/1, VRF RED]---- nx2
       ---[Ethernet1/2, VRF BLUE]---
 lo0: 192.168.255.1/32 (NVE source)    lo0: 192.168.255.2/32
 lo1: 10.9.0.1/32 (VRF RED)            lo1: 10.9.0.2/32 (VRF RED)
 lo2: 10.9.1.1/32 (VRF BLUE)           lo2: 10.9.1.2/32 (VRF BLUE)
 RED link:  10.1.12.0/31               RED link:  10.1.12.1/31
 BLUE link: 10.2.12.0/31               BLUE link: 10.2.12.1/31
```

| VRF  | L3 VNI | VLAN | RD                | EVPN route targets     |
| ---- | ------ | ---- | ----------------- | ---------------------- |
| RED  | 15001  | 100  | 192.168.255.<n>:1 | import 1:1, export 1:1 |
| BLUE | 15002  | 200  | 192.168.255.<n>:2 | export 2:2 (no import) |

## What this lab is for

[batfish/batfish#10698](https://github.com/batfish/batfish/issues/10698):
an NX-OS VRF that has an L3 VNI and imports the EVPN route target it exports
still advertises its redistributed routes to an iBGP neighbor inside the VRF.
Each switch installs the other's VRF RED loopback as an iBGP route
(`show/<node>/show_ip_route_vrf_all.txt`, `show/<node>/show_ip_bgp_vrf_all.txt`).

VRF BLUE is the same except that it has no `route-target import ... evpn`
line. It is the case in which the issue reports that Batfish already
exchanges the routes, so a difference in VRF RED alone points at the import.

`test_main_rib_routes` and `test_bgp_rib_routes` compare each switch's VRF
routes with Batfish's. Batfish has both iBGP sessions established, and each
switch learns the other's VRF BLUE loopback, but neither learns the other's
VRF RED loopback, so both tests fail on both switches.

Neither switch has an `l2vpn evpn` session or address family, and each
switch's EVPN table (`show/<node>/show_bgp_l2vpn_evpn.txt`) is empty.

`test_vxlan_l3_vnis` compares the L3 VNIs that `show nve vni` lists as Up
with Batfish's `evpnL3VniProperties`, which lists an L3 VNI only for a switch
with an `l2vpn evpn` neighbor, so it is empty here
([batfish/lab-validation#644](https://github.com/batfish/lab-validation/issues/644)).

## Checks

`checks.yaml` waits for the iBGP session in each VRF on both sides and for
each switch to install the other's loopback in each VRF.
