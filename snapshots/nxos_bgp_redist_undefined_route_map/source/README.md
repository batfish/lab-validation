# nxos_bgp_redist_undefined_route_map — Cisco NX-OS `redistribute` through an undefined route-map

Two Cisco N9Kv routers in an eBGP session. r1 redistributes its static and
connected routes into BGP, each through a route-map that its config never
defines. r2 only peers with r1, so what it learns shows what r1 advertised.

```
   r1 (AS 65001) ---[Ethernet1/1]---[Ethernet1/1]--- r2 (AS 65002)
   10.0.12.0/31                                     10.0.12.1/31
   loopback0 1.1.1.1/32  (network statement)
   loopback1 10.1.1.1/32 (connected only)
   static 10.100.0.0/24 -> Null0
```

## What this lab exercises

`redistribute ... route-map NAME` under `router bgp` when NAME is not
defined, tracked in
[batfish/batfish#10714](https://github.com/batfish/batfish/issues/10714).
r1's BGP config:

```
router bgp 65001
  address-family ipv4 unicast
    network 1.1.1.1/32
    redistribute static route-map UNDEFINED_STATIC
    redistribute direct route-map UNDEFINED_DIRECT
```

Neither `UNDEFINED_STATIC` nor `UNDEFINED_DIRECT` exists on r1.

What the N9Kv (NX-OS 10.3(9)) does: an undefined route-map permits
nothing, so neither `redistribute` statement redistributes any route.
r1's BGP table holds only 1.1.1.1/32, from the `network` statement, and
that is the only route r2 learns. The static route 10.100.0.0/24 and the
connected routes 10.1.1.1/32 and 10.0.12.0/31 are in r1's routing table and
in neither router's BGP table.

The same result was seen on every bring-up and after clearing the session,
flapping r1's link and shutting the neighbor on r2. Defining
`route-map UNDEFINED_STATIC permit 10` made r1 redistribute 10.100.0.0/24
and r2 learn it; removing the route-map again withdrew it.

## Checks

`checks.yaml` requires the eBGP session up on both sides and 1.1.1.1/32 in
r2's routing table, so the session is known to carry routes. The
redistributed routes, which the device does not advertise, are what the lab
records, so they have no check.

## Batfish coverage

Batfish's NX-OS conversion leaves out the route-map condition when the
route-map is undefined, so it redistributes every static and connected
route into BGP (batfish/batfish#10714). `validation/sickbay.yaml` marks the
BGP RIB tests on r1 and r2 and the main RIB test on r2 as expected
failures for that.
