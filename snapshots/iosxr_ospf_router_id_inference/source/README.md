# iosxr_ospf_router_id_inference

Tests the OSPF router ID that IOS XR infers when the process has no
`router-id`, the router has no global `router-id` and no loopback, and
the process's interfaces are in more than one area (batfish/batfish#7868).

## Topology

One IOS XRv 6.0.1 router under test and two FRR 10.7.1 neighbors. Every
link is OSPF point-to-point.

| xr interface | Address     | Area | Neighbor  | Neighbor address |
| ------------ | ----------- | ---- | --------- | ---------------- |
| Gi0/0/0/0    | 10.0.0.2/31 | 1    | frr1 eth1 | 10.0.0.3/31      |
| Gi0/0/0/1    | 10.0.0.4/31 | 0    | frr2 eth1 | 10.0.0.5/31      |
| Gi0/0/0/2    | 10.0.0.0/31 | 0    | frr2 eth2 | 10.0.0.1/31      |
| Gi0/0/0/3    | 10.0.0.6/31 | 1    | frr1 eth2 | 10.0.0.7/31      |

frr1 (router ID 192.0.2.1) advertises its loopback 192.0.2.1/32 in area 1;
frr2 advertises its loopback 192.0.2.2/32 in area 0.

The addresses are chosen so that each candidate rule gives a different
router ID: the first interface by name (Gi0/0/0/0, 10.0.0.2), the first
interface of the lowest area (Gi0/0/0/1, 10.0.0.4), the lowest address
(10.0.0.0) and the highest (10.0.0.6).

frr2's router ID is set to 10.0.0.4 on purpose. A router drops OSPF
hellos that carry its own router ID, so if xr took 10.0.0.4 as its router
ID, frr2 and xr would form no adjacency and neither FRR router would
learn the other's loopback. The router ID xr chose therefore shows in the
routing tables.

## Results

After booting with this configuration, xr takes 10.0.0.2, the address of
Gi0/0/0/0, the first interface by name, which is in area 1. All four
adjacencies come up: xr learns 192.0.2.1/32 over Gi0/0/0/0 and Gi0/0/0/3
and 192.0.2.2/32 over Gi0/0/0/1 and Gi0/0/0/2. frr2's OSPF database shows
xr's router LSA with advertising router 10.0.0.2, and both FRR routers
list xr as neighbor 10.0.0.2.

## Trials

xr's router ID (`show ospf`) was read in this lab and in three variants
of it. Each was brought up two ways: a fresh containerlab deploy, where
the image commits the startup config into a running router, and a
`reload` of xr with that config committed, so that the router's own boot
applies it. On a fresh deploy the interfaces come up (Gi0/0/0/3 first,
Gi0/0/0/0 last) before the OSPF process starts. On a reload the OSPF
process starts first and the interfaces come up from Gi0/0/0/0 to
Gi0/0/0/3.

| Variant                                   | OSPF interfaces (area: interface address)                    | Fresh deploy       | Reload                       |
| ----------------------------------------- | ------------------------------------------------------------ | ------------------ | ---------------------------- |
| this lab                                  | 0: Gi1 10.0.0.4, Gi2 10.0.0.0; 1: Gi0 10.0.0.2, Gi3 10.0.0.6 | 10.0.0.2, 10.0.0.2 | 10.0.0.2, 10.0.0.2, 10.0.0.2 |
| Gi0/0/0/0 not in OSPF                     | 0: Gi2 10.0.0.0; 1: Gi1 10.0.0.4, Gi3 10.0.0.6               | 10.0.0.4, 10.0.0.4 | 10.0.0.4, 10.0.0.4           |
| areas swapped                             | 0: Gi0 10.0.0.2, Gi3 10.0.0.6; 1: Gi1 10.0.0.4, Gi2 10.0.0.0 | 10.0.0.2, 10.0.0.2 | 10.0.0.2, 10.0.0.2           |
| Gi0/0/0/0 and Gi0/0/0/1 addresses swapped | 0: Gi1 10.0.0.2, Gi2 10.0.0.0; 1: Gi0 10.0.0.4, Gi3 10.0.0.6 | 10.0.0.4, 10.0.0.4 | 10.0.0.4, 10.0.0.4           |

In every trial xr took the address of its first OSPF interface by name,
whatever its area. Neither the first interface of the lowest area, nor
the lowest or highest address, nor the first interface to come up fits
every trial.

The other answer comes only from configuring the process on a running
router. When `router ospf 1` is removed and configured again while xr is
running, xr takes 10.0.0.4, the first interface of area 0, whether the
interfaces were already up or are brought up in the same commit. frr2's
adjacencies then stay down. A reload with that same configuration
committed brings xr back to 10.0.0.2. Once chosen, the router ID is kept:
`clear ospf process` and shutting down interfaces do not change it.

The lab records the state after a fresh deploy, which matches the state
after a reload.

`checks.yaml` checks, from the FRR side, that each FRR router learns the
other's loopback over both of its links to xr, since `validate` has no
IOS XR checks.
