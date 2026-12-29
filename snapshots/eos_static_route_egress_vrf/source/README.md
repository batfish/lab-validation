# eos_static_route_egress_vrf

Arista cEOS lab for a static inter-VRF route: a static route in one VRF
whose next hop is resolved in a different VRF, written with `egress-vrf`.
The configuration is the one from batfish/batfish#10681.

## Topology

```
sw                                       r
  Et1 10.0.1.1/24   (vrf A)  ------  Et1 10.0.1.10/24
  Et2 10.0.2.1/24   (vrf B)  ------  Et2 10.0.2.2/24
  Et3 10.0.3.1/24   (vrf A)  ------  Et3 10.0.3.254/24
```

`sw` is the device under test:

```
ip route vrf A 0.0.0.0/0 10.0.3.254
ip route vrf A 10.9.0.0/24 egress-vrf B 10.0.2.2
ip route vrf B 10.9.0.0/24 10.0.2.2
```

The route in vrf B is a control case: the same prefix and next hop, in the
next hop's own VRF. `r` owns the next hops (10.0.2.2 and 10.0.3.254) and the
source address 10.0.1.10, all in its default VRF.

## What the device does

cEOS 4.36.0.1F installs `10.9.0.0/24` in vrf A as a static route via
10.0.2.2 on Ethernet2, an interface of vrf B; `show ip route vrf A` marks it
`(egress VRF B)` and the JSON output has `"egressVrf": "B"` on the via. So
traffic in vrf A for 10.9.0.0/24 leaves through Ethernet2, not by vrf A's
default route out of Ethernet3. The route is withdrawn from vrf A while
Ethernet2 is down and comes back when it is up again.

## What Batfish does

Batfish reports `ip route vrf A 10.9.0.0/24 egress-vrf B 10.0.2.2` as
unrecognized syntax and drops the route, so vrf A has only its default route
for 10.9.0.0/24. `test_main_rib_routes` for `sw` is an expected failure for
batfish/batfish#10681. The control route in vrf B matches the device.

The test checks that the route is present, not the VRF its next hop is
resolved in: the EOS parser drops `egressVrf`, and the next hop of a static
route is not compared. A Batfish route in vrf A that resolves 10.0.2.2 in vrf A,
and so leaves by the default route out of Ethernet3, also passes.

All the routes the lab needs are covered by `checks.yaml`. There is no
routing protocol, and no session is down by design.
