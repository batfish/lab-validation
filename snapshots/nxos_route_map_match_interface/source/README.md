# nxos_route_map_match_interface — Cisco NX-OS route-map `match interface`

Two Cisco N9Kv routers joined by two links. They run eBGP over the first
link only. r1 redistributes four static routes and its connected routes into
BGP through a route-map that permits only `match interface Ethernet1/1`. r2
only peers with r1, so what r2 learns shows which of r1's routes the
route-map matched.

```
   r1 (AS 65001) ---[Ethernet1/1]---[Ethernet1/1]--- r2 (AS 65002)
   10.0.12.0/31          eBGP                         10.0.12.1/31
   r1 ---------------[Ethernet1/2]---[Ethernet1/2]--- r2
   10.0.21.0/31        no BGP                         10.0.21.1/31
```

## What this lab exercises

`match interface` in NX-OS route-maps, tracked in
[batfish/batfish#6502](https://github.com/batfish/batfish/issues/6502).
Cisco documents the clause as "Matches any routes that have their next hop
out one of the configured interfaces." r1's config:

```
ip route 10.101.0.0/24 10.0.12.1               ! next-hop IP only, out Ethernet1/1
ip route 10.102.0.0/24 Ethernet1/1 10.0.12.1   ! interface and IP
ip route 10.103.0.0/24 10.0.21.1               ! next-hop IP only, out Ethernet1/2
ip route 10.104.0.0/24 Ethernet1/2 10.0.21.1   ! interface and IP

route-map RM permit 10
  match interface Ethernet1/1

router bgp 65001
  address-family ipv4 unicast
    redistribute static route-map RM
    redistribute direct route-map RM
```

The cases are static routes whose next hop leaves by Ethernet1/1 or by
Ethernet1/2, in each case given either as an IP address only (the device
resolves the outgoing interface) or with the interface named. The connected
routes are 10.0.12.0/31 (Ethernet1/1), 10.0.21.0/31 (Ethernet1/2) and
1.1.1.1/32 (loopback0).

What the N9Kv (NX-OS 10.3(9)) does: RM matches a route by the interface its next hop
leaves through, whether or not the route names that interface. r1
redistributes 10.101.0.0/24 (next hop 10.0.12.1 only, resolved out
Ethernet1/1), 10.102.0.0/24 (Ethernet1/1 10.0.12.1) and the connected
10.0.12.0/31, and r2 learns those three. 10.103.0.0/24, 10.104.0.0/24,
10.0.21.0/31 and 1.1.1.1/32 leave by Ethernet1/2 or loopback0, are not
matched, and are in neither router's BGP table.

The same result was seen on two bring-ups from scratch. It also held after
`clear ip bgp *`, after flapping either link, after shutting the neighbor on
either side, after bringing the session back before Ethernet1/1, and after
removing 10.101.0.0/24's static route and adding it again.

## Checks

`checks.yaml` requires the eBGP session up on both sides, both links up
(r1's static routes out Ethernet1/2 installed and r2's connected
10.0.21.0/31 present), and 10.102.0.0/24 in r2's routing table. Which of
r1's other routes reach r2 is what the lab records, so those have no check.

## Batfish coverage

Batfish matches `match interface` only against a next-hop interface written
in the route, not the interface a next-hop IP resolves to. It redistributes
10.102.0.0/24 and 10.0.12.0/31 as the device does, but not 10.101.0.0/24. So
`test_bgp_rib_routes` (r1, r2) and `test_main_rib_routes` (r2) are expected
failures for batfish/batfish#6502. Every other case matches the device.
