# nxos_vxlan_global_mcast_group — NX-OS L2 VNIs under a global mcast-group

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs with the same NVE and the same three L2
VNIs. The NVE has `host-reachability protocol bgp` and a global L2 multicast
group, `global mcast-group 239.1.1.30 L2`. Each VNI picks how it floods BUM
(broadcast, unknown unicast, multicast) traffic in a different way.

```
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

| VNI   | VLAN | under `member vni`                 | what NX-OS does                                           |
| ----- | ---- | ---------------------------------- | --------------------------------------------------------- |
| 10010 | 10   | `mcast-group 239.1.1.10`           | floods to 239.1.1.10                                      |
| 10020 | 20   | `ingress-replication protocol bgp` | ingress replication to the EVPN IMET peers (`UnicastBGP`) |
| 10030 | 30   | nothing                            | floods to the global group 239.1.1.30                     |

## What this lab is for

[batfish/batfish#10739](https://github.com/batfish/batfish/issues/10739):
`ingress-replication protocol bgp` under a VNI takes precedence over the
NVE's `global mcast-group ... L2`. NX-OS lists VNI 10020 in `show nve vni`
with the multicast group `UnicastBGP` and, in `show nve vni
ingress-replication`, replicates it to the other VTEP, learned from its EVPN
Type 3 (IMET) route (`BGP-IMET`). The global group applies only to VNI 10030,
which has neither a group of its own nor ingress replication.

Each VTEP originates an IMET route only for VNI 10020, the one VNI that uses
ingress replication. It originates none for the multicast VNIs 10010 and
10030 (`show/<node>/show_bgp_l2vpn_evpn.txt`).

Batfish's tests that compare these:

- `test_vxlan_vni_properties` compares each L2 VNI's multicast group with
  `show nve vni` and its flood list with `show nve vni ingress-replication`.
- `test_evpn_rib_routes` compares the EVPN routes with `show bgp l2vpn evpn`.

No PIM is configured: NX-OS brings the multicast VNIs up without it, and
nothing in the lab needs BUM traffic to be delivered.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback, for `nve1`
to be up and for the BGP session on both sides. The `ipv4 unicast` address
family carries no route: it is configured so that `show ip bgp summary`,
which the checks read, lists the session. The IMET routes for VNI 10020
arrive over that session within seconds of it coming up; no check type reads
EVPN routes or a VNI's replication list yet.
