# nxos_evpn_hmm_host_route — NX-OS HMM host routes on an anycast gateway

Two Cisco N9Kv (NX-OS 10.3(9)) VTEPs in an iBGP `l2vpn evpn` session, and
one host, h1 (FRR), behind nx1. Both VTEPs have VLAN 10 on L2 VNI 10010, and
an SVI `Vlan10` in VRF `TENANT` (L3 VNI 50999 on VLAN 999) with the same
address, 10.10.10.1/24, in `fabric forwarding mode anycast-gateway`, with
`fabric forwarding anycast-gateway-mac 0000.2222.3333`.

```
            h1 eth1 10.10.10.11/24 (gateway 10.10.10.1)
               |
          [Ethernet1/2] access VLAN 10
   nx1 ---[Ethernet1/1]---[Ethernet1/1]--- nx2
 lo0: 1.1.1.1/32 (VTEP)                  lo0: 2.2.2.2/32 (VTEP)
 link: 10.1.12.1/30                      link: 10.1.12.2/30
 Vlan10: 10.10.10.1/24 anycast gateway   Vlan10: 10.10.10.1/24 anycast gateway
 iBGP AS 65000 between loopbacks (ipv4 unicast + l2vpn evpn), static routes
```

h1 pings 10.10.10.1 every five seconds (the `exec` line of its node in
`topology.clab.yml`), so nx1 learns it by ARP and keeps it learned. h1's MAC
address is not configured: containerlab picks a new one at each deploy, so
the MAC in the Type 2 routes differs from one collection to the next.

## What this lab is for

[batfish/lab-validation#61](https://github.com/batfish/lab-validation/issues/61):
the NX-OS validator used to drop every main RIB route with protocol `hmm`.
This lab gives NX-OS such routes to compare with Batfish's, which models them
as `HmmRoute`: for each SVI with an anycast gateway, a /32 route to each
address of each layer-3 neighbor, with admin distance 190 and the SVI as next
hop.

What NX-OS does (`show/<node>/show_ip_route_vrf_all.txt`, VRF `TENANT`):

- nx1, which learned h1 by ARP on `Vlan10`, has
  `10.10.10.11/32 ... *via 10.10.10.11, Vlan10, [190/0], hmm`.
- nx1 advertises h1 as an EVPN Type 2 (MAC/IP) route
  (`show/<node>/show_bgp_l2vpn_evpn.txt`). nx2 has no host on VLAN 10 and no
  HMM route. It installs h1's address from that Type 2 route:
  `10.10.10.11/32 ... *via 1.1.1.1%default, [200/0], bgp-65000, internal,
... segid: 50999 tunnelid: 0x1010101 encap: VXLAN`.

`test_main_rib_routes` compares these routes with Batfish's main RIB. Batfish
computes nx1's HMM route, but originates no Type 2 route for h1, so nx2 lacks
the /32 ([batfish/batfish#10787](https://github.com/batfish/batfish/issues/10787)).
See `validation/sickbay.yaml` for the tests that fail and why.

## Checks

`checks.yaml` waits for each VTEP's route to the other's loopback, for the
BGP session on both sides, for `Vlan10` up on both VTEPs, for nx1's HMM
route to h1 and for nx2's route to h1 from nx1's Type 2 route. The
`ipv4 unicast` address family carries no route: it is configured so that
`show ip bgp summary`, which the checks read, lists the session. h1 runs no
routing protocol.
