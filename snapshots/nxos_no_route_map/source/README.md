# nxos_no_route_map — Cisco NX-OS `no route-map`

Two Cisco N9Kv routers in an eBGP session. r1 redistributes two static
routes into BGP through a route-map whose first definition its config
removes with `no route-map FOO` before defining it again. r2 only peers with
r1, so what it learns shows what r1's route-map let through.

```
   r1 (AS 65001) ---[Ethernet1/1]---[Ethernet1/1]--- r2 (AS 65002)
   10.0.12.0/31                                     10.0.12.1/31
   static 10.100.0.0/24, 10.200.0.0/24 -> Null0
```

## What this lab exercises

`no route-map NAME` on NX-OS, tracked in
[batfish/batfish#8654](https://github.com/batfish/batfish/issues/8654).
r1's config, in this order:

```
route-map FOO deny 10
  match ip address prefix-list PL_A      ! 10.100.0.0/24
route-map FOO permit 20
  match ip address prefix-list PL_B      ! 10.200.0.0/24
no route-map FOO
route-map FOO permit 30
  match ip address prefix-list PL_A

router bgp 65001
  address-family ipv4 unicast
    redistribute static route-map FOO
```

What the N9Kv (NX-OS 10.3(9)) does: `no route-map FOO` removes every entry
of FOO, not one sequence, and the later `route-map FOO permit 30` starts a
new route-map with that single entry. `show route-map` lists only
`FOO, permit, sequence 30`, and the running config has no `deny 10` or
`permit 20`. So r1 redistributes only 10.100.0.0/24, and r2 learns only that
prefix; 10.200.0.0/24 is in neither router's BGP table. Had the old entries
survived, the outcome would be the reverse for both prefixes.

The same result was seen on every bring-up and after clearing the session,
flapping the link and shutting the neighbor on either side.

FOO is defined again rather than left removed because a `redistribute`
that names a route-map that does not exist is a different behavior
(the N9Kv then redistributes nothing), which this lab leaves out.

## How this snapshot is built

The device's running config never prints `no route-map`, so a snapshot that
gave Batfish the running config would not exercise the command at all. This
snapshot's `checks.yaml` sets `configs_from_startup: true`, so
`configs/<node>/<node>.cfg`, the file Batfish parses, is the startup config
in `source/configs/` exactly as the device was given it, and the device's
own `show running-config` is kept with the other show outputs in
`show/<node>/show_running-config.txt`.

The startup configs declare `interface Ethernet1/2-64` and `interface mgmt0`
with no settings, so that Batfish knows the ports the running config would
have listed. They change nothing on the device.

## Checks

`checks.yaml` requires the eBGP session up on both sides and
10.100.0.0/24 in r2's routing table. 10.200.0.0/24, which the removed entry
would have let through, is what the lab records, so it has no check.

## Batfish coverage

Batfish reports the `no route-map FOO` line as unrecognized syntax and keeps
FOO's removed entries. It redistributes 10.200.0.0/24 and drops
10.100.0.0/24, the opposite of the device, so `test_bgp_rib_routes` (r1, r2)
and `test_main_rib_routes` (r2) are expected failures for
batfish/batfish#8654.
