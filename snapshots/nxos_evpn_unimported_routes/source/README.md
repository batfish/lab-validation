# nxos_evpn_unimported_routes — NX-OS EVPN routes that no local VNI imports

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs in an iBGP `l2vpn evpn` session. Each
has one L2 VNI, and the two VNIs differ, so neither VTEP has a VNI that
imports the EVPN route the other originates.

```
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

| node | VLAN | L2 VNI | RD (auto)     | route targets (auto) |
| ---- | ---- | ------ | ------------- | -------------------- |
| nx1  | 10   | 5010   | 1.1.1.1:32777 | 65000:5010           |
| nx2  | 20   | 5020   | 2.2.2.2:32787 | 65000:5020           |

Both NVEs have `host-reachability protocol bgp` and `ingress-replication
protocol bgp`, so each VTEP originates an EVPN Type 3 (IMET) route for its
VNI and advertises it to the other. No host is attached, so there are no
Type 2 routes. Neither VTEP has `retain route-target all`, and neither is a
route reflector.

## What this lab is for

[batfish/batfish#10699](https://github.com/batfish/batfish/issues/10699):
an NX-OS VTEP that receives an EVPN route whose route target no local VNI or
VRF imports does not keep it. Each VTEP here sends its IMET route to the
other (`show/<node>/show_ip_bgp_all_neighbor.txt`, L2VPN EVPN section of the
neighbor: sent prefixes), and the other one drops it: its
`show/<node>/show_bgp_l2vpn_evpn.txt` lists only its own IMET route, under
its own RD.

`test_evpn_rib_routes` compares each node's EVPN table with Batfish's EVPN
RIB. Each node's table holds a route, so the test compares it: a route that
Batfish keeps and the device does not is reported as extra.

Since the two VNIs differ, no VNI floods to the other VTEP: each VNI's line
in `show/<node>/show_nve_vni_ingress-replication.txt` lists no remote VTEP.
`test_vxlan_vni_properties` compares that with each VNI's flood list in
Batfish's `vxlanVniProperties`. Batfish floods a VNI to the VTEP of every IMET
route in its EVPN RIB
([batfish/batfish#10737](https://github.com/batfish/batfish/issues/10737)),
so a route that Batfish keeps and the device does not also shows here.

If VNI 5020 is added to nx1, nx1 accepts nx2's route and lists it under
nx2's RD and under its own RD for VNI 5020. So the route is dropped because
no VNI imports it. The lab does not include that case.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback and for the
BGP session on both sides. The `ipv4 unicast` address family carries no
route: it is configured so that `show ip bgp summary`, which the checks read,
lists the session.
