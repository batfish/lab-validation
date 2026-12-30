# nxos_vxlan_static_ir_retain_rt — static ingress replication on a VTEP that keeps EVPN routes

What two Cisco N9Kv (NX-OS 10.3(9)) VTEPs show about a VNI with
`ingress-replication protocol static` on a VTEP that keeps the EVPN Type 3
routes it receives (batfish/batfish#10696): it still replicates only to its
configured `peer-ip`s. Batfish also adds the VTEP of a kept route to the
flood list of VNI 5020.

Both VTEPs have the same two L2 VNIs (5010 on VLAN 10, 5020 on VLAN 20) on
`nve1`.

```
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

| node | `host-reachability protocol` | VNI 5010                                                 | VNI 5020                                                    |
| ---- | ---------------------------- | -------------------------------------------------------- | ----------------------------------------------------------- |
| nx1  | `bgp`                        | `ingress-replication protocol bgp`                       | `ingress-replication protocol bgp`                          |
| nx2  | none (flood and learn)       | `ingress-replication protocol static`, `peer-ip 1.1.1.1` | `ingress-replication protocol static`, `peer-ip 192.0.2.99` |

On nx2, `router bgp 65000` also has `retain route-target all` under
`address-family l2vpn evpn`, and nx1 is a `route-reflector-client` of nx2
for l2vpn evpn. Either line makes nx2 keep the EVPN routes nx1 sends it,
though none of nx2's VNIs is in EVPN mode. 192.0.2.99 belongs to no device
in the lab: it is there so that a flood list learned from nx1's IMET route
can be told apart from nx2's static one.

## What this lab is for

[batfish/batfish#10696](https://github.com/batfish/batfish/issues/10696):
which VTEPs an NX-OS VNI with `ingress-replication protocol static`, on an
NVE without `host-reachability protocol bgp`, floods BUM traffic to when
the VTEP keeps the EVPN Type 3 (IMET) routes it receives.
`nxos_vxlan_ingress_replication` is the same lab without those two lines:
there nx2 discards nx1's EVPN routes.

NX-OS accepts both lines on nx2, and nx2 keeps nx1's two IMET routes
(`show/nx2/show_bgp_l2vpn_evpn.txt`). Its static VNIs still replicate only
to their `peer-ip`s (`show/nx2/show_nve_vni_ingress-replication.txt`):
VNI 5010 to 1.1.1.1 and VNI 5020 to 192.0.2.99, each with source `CLI`.
No VTEP is learned from a kept IMET route (`BGP-IMET`). Each of the two
lines alone keeps the routes too, and the replication lists stay the same.

`test_vxlan_vni_properties` compares those lists with the flood list of
each VNI in Batfish's `vxlanVniProperties`. Batfish adds 1.1.1.1, the VTEP
of the kept IMET route, to VNI 5020's flood list on nx2; the expected
failure in `validation/sickbay.yaml` records that.

nx1's VNIs replicate to no VTEP: nx2 originates no IMET route, since its
NVE has no `host-reachability protocol bgp`.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback, for the
BGP session on both sides, for nx1's IMET routes for both VNIs in nx2's
`show bgp l2vpn evpn`, and for both of nx2's VNIs in
`show nve vni ingress-replication`. It does not ask which VTEPs VNI 5020
replicates to. The `ipv4 unicast` address family carries no route: it is
configured so that `show ip bgp summary`, which the checks read, lists the
session.
