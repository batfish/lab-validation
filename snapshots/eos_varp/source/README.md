# eos_varp

What Arista EOS does with VARP (`ip virtual-router address` on an SVI and
`ip virtual-router mac-address`), for batfish/batfish#7863. Batfish parses
both commands but does not model them ("This feature is not currently
supported").

## Topology

```text
                     VLAN 10, 10.0.0.0/24
  h1 eth1 10.0.0.10 ---- Et1  r1  Et2 ---- Et1  r2
                         Vlan10 10.0.0.2         Vlan10 10.0.0.3
                         virtual 10.0.0.1        virtual 10.0.0.1
                         Loopback1 10.9.9.9/32   Loopback1 10.8.8.8/32
```

- r1 and r2 (cEOS) have the configuration of batfish/batfish#7863:
  `ip virtual-router mac-address 001c.7300.0999` and, on Vlan10,
  `no autostate`, an address of their own (10.0.0.2/24, 10.0.0.3/24) and
  `ip virtual-router address 10.0.0.1`. Ethernet1 and Ethernet2 of r1 and
  Ethernet1 of r2 are access ports in VLAN 10, so r1 is also the switch
  between h1 and r2.
- h1 (FRR) uses the VARP address as its gateway: `ip route 10.9.9.9/32
10.0.0.1` and `ip route 10.8.8.8/32 10.0.0.1`. It runs iBGP (AS 65000)
  from 10.0.0.10 with r1's Loopback1 (10.9.9.9) and r2's Loopback1
  (10.8.8.8). r1 routes 10.8.8.8/32 via 10.0.0.3.
- h1 announces 198.51.100.0/24, r1 192.0.2.0/24 and r2 203.0.113.0/24.

## What the device does

r1 and r2 (cEOS 4.36.0.1F) both answer ARP for 10.0.0.1 with the virtual
MAC 00:1c:73:00:09:99, and `show ip virtual-router` lists 10.0.0.1 as
active on Vlan10 of each. h1 sends both sessions' packets to the virtual
MAC; r1, which has that MAC on its CPU, receives them, delivers those for
10.9.9.9 itself and routes those for 10.8.8.8 to r2. Both sessions are
Established, h1 has 192.0.2.0/24 via 10.9.9.9 and 203.0.113.0/24 via
10.8.8.8, and r1 and r2 have 198.51.100.0/24 via 10.0.0.10. Neither
router reports the shared 10.0.0.1 as a conflict, and VARP adds no route
(`show ip route` has only the connected 10.0.0.0/24 on Vlan10). The
virtual address is not in `show interfaces` (its `virtualIp` field is for
`ip address virtual`, and is 0.0.0.0 here).

See `show/h1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/r1/show_ip_bgp_neighbors_vrf_all_|_json.txt` for the session states,
and the main RIBs of h1, r1 and r2 for the routes.

## What Batfish should show

h1's main and BGP RIBs should hold 192.0.2.0/24 via 10.9.9.9 and
203.0.113.0/24 via 10.8.8.8, and r1's and r2's 198.51.100.0/24 via
10.0.0.10. A model that ignores VARP gives 10.0.0.1 no owner on VLAN 10,
so h1's ARP for its next hop fails, neither session comes up and all of
those routes are missing (`test_main_rib_routes` and `test_bgp_rib_routes`
on h1, r1 and r2).

Links use MTU 1500 rather than containerlab's default 9500, so that the
FRR interface MTU matches what Batfish assumes.
