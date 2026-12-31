# eos_static_route_egress_vrf_recursive

Arista cEOS lab for a static inter-VRF route whose next hop is not on a
connected subnet of the egress VRF: the egress VRF reaches the next hop by a
route of its own, so the next hop is resolved recursively there. The
configuration is the one from batfish/batfish#10763. For a next hop on a
connected subnet of the egress VRF, see `eos_static_route_egress_vrf`.

## Topology

```
sw                                   r
  Et1 10.0.1.1/24 (vrf A)  ------  Et1 10.0.1.10/24 (vrf H, the host)
  Et2 10.0.2.1/24 (vrf B)  ------  Et2 10.0.2.2/24  (default vrf)
  Et3 10.0.3.1/24 (vrf A)  ------  Et3 10.0.3.254/24 (default vrf)
                                   Lo0 10.9.0.1/32  (default vrf)
```

`sw` is the device under test:

```
ip route vrf B 192.168.0.1/32 10.0.2.2
ip route vrf A 10.9.0.0/24 egress-vrf B 192.168.0.1
```

VRF A has no other route to 10.9.0.0/24, and VRF B has no route to
10.9.0.0/24 at all. `r`'s VRF H stands in for a host in sw's VRF A (default
route via 10.0.1.1). `r`'s default VRF owns 10.0.2.2 and 10.9.0.1 and sends
replies for 10.0.1.0/24 back to sw's VRF A over Ethernet3, so the return
path does not depend on sw's VRF B.

## What the device does

cEOS 4.36.0.1F resolves 192.168.0.1 in VRF B through VRF B's static route
and installs `10.9.0.0/24` in VRF A via 10.0.2.2 on Ethernet2, marked
`(egress VRF B)`; the JSON output has `"nexthopAddr": "10.0.2.2"`,
`"interface": "Ethernet2"` and `"egressVrf": "B"` on the via. The host's
ping to 10.9.0.1 is answered (`show/r/ping_vrf_H_...txt`), which
`show/connectivity.yaml` records as `accepted`.

The route is withdrawn from VRF A while Ethernet2 is down at either end, and
while VRF B has no route to 192.168.0.1, and it comes back when they return.

## What Batfish does

Batfish models the route as a next-hop VRF (`vrf B`) and so looks up the
packet's destination, 10.9.0.1, in VRF B rather than the next hop
192.168.0.1. VRF B has no route to 10.9.0.1, and the traceroute ends in
`NO_ROUTE`. `test_connectivity_matrix` is an expected failure for
batfish/batfish#10763.

`test_main_rib_routes` passes for `sw`: the EOS route comparison matches a
next-hop VRF route on its egress VRF only, not on the next hop it resolves
to.

All the routes the lab needs, and the host's ping, are covered by
`checks.yaml`. There is no routing protocol, and no session is down by
design.
