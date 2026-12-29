# iosxe_ip_local_policy

One Cisco IOS-XE router (CSR1000v 17.3.8a) that applies a route-map to the
traffic it originates itself with `ip local policy route-map`. It is the lab
for batfish/batfish#5814, which reports that Batfish's unusedStructures
question listed a route-map as unused when its only reference was
`ip local policy route-map`.

## What the device does

r1 has the route-map and access list from the issue:

- `ip local policy route-map PBR-LOCAL`;
- route-map `PBR-LOCAL` entry 15 matches access list `PBR-ICMP` (ICMP to or
  from 10.10.10.10, r1's Loopback0) and sets next hop 10.10.10.1.

Route-map `UNUSED-RM`, with its access list `UNUSED-ACL`, is referenced by
nothing, as a control.

IOS-XE uses `PBR-LOCAL` for local policy routing. `show ip local policy`
(`show/r1/show_ip_local_policy.txt`) begins
`Local policy routing is enabled, using route map PBR-LOCAL` and lists that
route-map. ICMP that r1 originates from 10.10.10.10 is evaluated by it: with
`debug ip policy` the device logs `policy match` and
`route map PBR-LOCAL, item 15, permit`, and the route-map's
`Policy routing matches` counter rises, while `UNUSED-RM`'s stays at 0.
r1 has no route to 10.10.10.1, so the device then logs
`policy rejected -- normal forwarding`. The packet counter in the collected
output depends on what traffic r1 sent before collection; no test reads it.

The device gave the same `show ip local policy` on every bring-up. Removing
the local policy makes it print `Local policy routing is disabled`; pointing
it at `UNUSED-RM` makes it name `UNUSED-RM`.

## What the lab tests

- `test_unused_structures`: no route-map that Batfish reports as unused may
  be the one `show ip local policy` says local policy routing uses. A report
  of `PBR-LOCAL` fails the test. A report of `UNUSED-RM` passes; the test
  does not require one.

r1 has no links and no routing sessions. `checks.yaml` checks that Loopback0
is up and its connected route is installed.
