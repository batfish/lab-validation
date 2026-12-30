# nxos_evpn_ir_flood_list_vni — NX-OS ingress-replication flood list per VNI

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs in an iBGP `l2vpn evpn` session. nx1
has two L2 VNIs, and nx2 has only one of them.

```
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

| node | VLAN | L2 VNI | route targets (auto) |
| ---- | ---- | ------ | -------------------- |
| nx1  | 10   | 5010   | 65000:5010           |
| nx1  | 20   | 5020   | 65000:5020           |
| nx2  | 20   | 5020   | 65000:5020           |

Every VNI is a member of `nve1` with `ingress-replication protocol bgp`, so
each VTEP originates an EVPN Type 3 (IMET) route for each of its VNIs and
advertises it to the other. No host is attached, so there are no Type 2
routes. Neither VTEP has `retain route-target all`, and neither is a route
reflector.

## What this lab is for

[batfish/batfish#10737](https://github.com/batfish/batfish/issues/10737):
an NX-OS VNI that floods by BGP ingress replication floods to the VTEPs of
the IMET routes imported for that VNI, and not to the VTEPs of IMET routes
for the device's other VNIs.

nx1 imports nx2's IMET route: it carries 65000:5020, which nx1's VNI 5020
imports. So in `show/nx1/show_nve_vni_ingress-replication.txt` VNI 5020 lists
2.2.2.2 and VNI 5010 lists no VTEP. `test_vxlan_vni_properties` compares each
VNI's replication list with its flood list in Batfish's `vxlanVniProperties`.

Unlike `nxos_evpn_unimported_routes`, where the only IMET route each VTEP
receives is one that no local VNI imports, the route here is imported, so
the extra VTEP that Batfish puts on VNI 5010's flood list does not come from
a route that the device drops
([batfish/batfish#10699](https://github.com/batfish/batfish/issues/10699)).

nx2 receives nx1's IMET route for VNI 5010 too, which no VNI on nx2 imports:
`show/nx2/show_bgp_l2vpn_evpn.txt` shows which of nx1's routes nx2 keeps,
and `test_evpn_rib_routes` compares that with Batfish's EVPN RIB.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback, for the
BGP session on both sides, and for VNI 5020 to list the other VTEP on both.
It does not read VNI 5010's list, which is what the lab records. The
`ipv4 unicast` address family carries no route: it is configured so that
`show ip bgp summary`, which the checks read, lists the session.
