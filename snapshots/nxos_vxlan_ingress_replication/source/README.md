# nxos_vxlan_ingress_replication — NX-OS VXLAN ingress replication modes

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs. Each has the same two L2 VNIs (5010 on
VLAN 10, 5020 on VLAN 20) on `nve1`. They differ in how the NVE learns its
peers and in how each VNI picks the VTEPs it floods BUM (broadcast, unknown
unicast, multicast) traffic to.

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

192.0.2.99 belongs to no device in the lab. It is there so that a flood list
learned from nx1's EVPN routes can be told apart from nx2's static one.

## What this lab is for

[batfish/batfish#8819](https://github.com/batfish/batfish/issues/8819) asks
whether Batfish's NX-OS extractor uses the right `host-reachability`
condition when it accepts or rejects `ingress-replication protocol static`
and `ingress-replication protocol bgp` under a VNI. Each startup config holds
one line that NX-OS rejects:

- nx1, VNI 5020: `ingress-replication protocol static` before
  `ingress-replication protocol bgp`. NX-OS answers "Cannot enable ingress
  replication static under VNI with host-reachability protocol bgp" and keeps
  only the `bgp` line.
- nx2, VNI 5010: `ingress-replication protocol bgp` before
  `ingress-replication protocol static`. NX-OS answers "Cannot enable ingress
  replication bgp under VNI without host-reachability protocol bgp" and keeps
  only the `static` line.

So the collected running configs (`configs/<node>/show_running-config.txt`)
hold only the lines NX-OS accepted. Batfish parses those files, so this lab
does not test what Batfish does with a rejected line. It covers the two
accepted combinations: `bgp` with `host-reachability protocol bgp` (nx1) and
`static` without it (nx2). Batfish's conditions agree with NX-OS on both.
The expected failures in `validation/sickbay.yaml` are differences in the
flood lists and EVPN routes, not in which lines are accepted. While they
remain, a change to the acceptance conditions would not change any test
result.

What NX-OS does with what it accepted is in
`show/<node>/show_nve_vni_ingress-replication.txt`: the VTEPs each VNI
replicates BUM traffic to, and where each came from (`CLI` for a `peer-ip`,
`BGP-IMET` for an EVPN Type 3 route):

- nx2 does not originate EVPN Type 3 (IMET) routes: its NVE has no
  `host-reachability protocol bgp`. So nx1's two VNIs replicate to no VTEP.
- nx1 originates an IMET route for each VNI (its `show_bgp_l2vpn_evpn.txt`)
  and advertises both to nx2. nx2's VNIs are not in EVPN mode, so nx2 keeps
  none of them: its L2VPN EVPN table is empty. Each of its VNIs replicates
  only to its `peer-ip`.

`test_vxlan_vni_properties` compares those lists with the flood list of each
VNI in Batfish's `vxlanVniProperties`.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback and for the
BGP session on both sides. The `ipv4 unicast` address family carries no
route: it is configured so that `show ip bgp summary`, which the checks read,
lists the session.
