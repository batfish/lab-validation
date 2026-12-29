# nxos_bgp_redist_ospf

Which OSPF routes Cisco NX-OS 10.3(9) (N9Kv) redistributes into BGP
under `redistribute ospf 1 route-map ALL`, where `ALL` is a route-map
with a single empty `permit` clause, for batfish/batfish#6397.

## Topology

r2 (Cisco NX-OS 10.3(9) (N9Kv)) is the router under test; ospf1, ospf4
and bgp3 are FRR 10.7.1.

```
ospf4 eth1 ---- eth2 ospf1 eth1 ---- Ethernet1/1 r2 Ethernet1/2 ---- eth1 bgp3
   10.0.14.0/31 area 1   10.0.12.0/31 area 0       10.0.23.0/31 eBGP 65002 -- 65003
```

| Node  | lo            | eth1 / Ethernet1/1 | eth2 / Ethernet1/2 |
| ----- | ------------- | ------------------ | ------------------ |
| ospf4 | 10.255.4.4/32 | 10.0.14.1/31       |                    |
| ospf1 | 10.255.0.1/32 | 10.0.12.0/31       | 10.0.14.0/31       |
| r2    | 10.255.0.2/32 | 10.0.12.1/31       | 10.0.23.0/31       |
| bgp3  |               | 10.0.23.1/31       |                    |

ospf1 is the ABR between area 0 and area 1 and an ASBR: it
redistributes two static routes, 10.100.1.0/24 as a type-1 and
10.100.2.0/24 as a type-2 external route. r2 is only in area 0, so it
learns OSPF routes of every kind:

| Prefix        | r2's OSPF route type |
| ------------- | -------------------- |
| 10.255.0.1/32 | intra-area           |
| 10.255.4.4/32 | inter-area           |
| 10.0.14.0/31  | inter-area           |
| 10.100.1.0/24 | type-1 external      |
| 10.100.2.0/24 | type-2 external      |

r2 redistributes OSPF process 1 into BGP through `ALL` and advertises
the result to bgp3 over eBGP. r2's loopback is not in OSPF.

## Results

r2 redistributes all five OSPF routes into BGP: intra-area,
inter-area, type-1 and type-2 external. Each is a local (`r`) BGP route
with weight 32768, origin incomplete and MED equal to its OSPF metric,
and bgp3 receives all five with AS path 65002:

| Prefix        | OSPF route type | MED at bgp3 |
| ------------- | --------------- | ----------- |
| 10.255.0.1/32 | intra-area      | 40          |
| 10.255.4.4/32 | inter-area      | 50          |
| 10.0.14.0/31  | inter-area      | 50          |
| 10.100.1.0/24 | type-1 external | 60          |
| 10.100.2.0/24 | type-2 external | 20          |

The result was the same after clearing r2's OSPF neighbors and BGP
session, flapping each of r2's links (so BGP came up before OSPF and
OSPF before BGP), flapping ospf4's link and restarting ospf1's OSPF
process, and on a second deployment from scratch.

Batfish computes the same five OSPF routes on r2, but its NX-OS
conversion of `redistribute ospf` matches only intra-area OSPF routes,
so r2's BGP RIB and bgp3's BGP and main RIBs have only 10.255.0.1/32.
`validation/sickbay.yaml` marks those tests as expected failures for
batfish/batfish#6397.

ospf1 sets the external routes' metric and type in the route-map rather
than with `redistribute static metric 20 route-map ...`: Batfish's FRR
parser does not accept the `metric` keyword on that line.

`checks.yaml` verifies, before collection, that the links and the BGP
session are up, that r2 has all five OSPF routes, and that bgp3 has
learned all five from r2 over BGP.
