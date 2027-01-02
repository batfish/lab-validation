# iosxr_static_route_multicast

Tests IOS XR static routes configured under `router static` /
`address-family ipv4 multicast`. IOS XR keeps them in the IPv4 multicast
table, which is used for RPF, and does not put them in the unicast RIB
that forwards traffic. batfish/batfish#11008 reports that Batfish
converts them into unicast static routes.

## Topology

| Node | Interface | Address      | Link            |
| ---- | --------- | ------------ | --------------- |
| xr   | Gi0/0/0/0 | 10.12.0.2/24 | to frr eth1     |
|      | Gi0/0/0/1 | 10.13.0.2/24 | to frr eth2     |
| frr  | eth1      | 10.12.0.1/24 | to xr Gi0/0/0/0 |
|      | eth2      | 10.13.0.1/24 | to xr Gi0/0/0/1 |

xr is IOS XRv 6.0.1 (the `cisco_xrv` kind, with `QEMU_CPU: qemu64`). frr
is FRR 10.7.1. It runs no routing protocol and only gives xr's next hops
an address on each link.

xr's static routes:

| Prefix      | Unicast next hop | Multicast next hop |
| ----------- | ---------------- | ------------------ |
| 10.8.0.0/24 | 10.12.0.1        | 10.13.0.1          |
| 10.9.0.0/24 | none             | 10.12.0.1          |

10.8.0.0/24 is in both address families, each with its own next hop, so
the unicast RIB shows which of them it took. 10.9.0.0/24 is in the
multicast address family only.

## Results

In `show route` the unicast RIB has 10.8.0.0/24 via 10.12.0.1 only, and
no 10.9.0.0/24. `show static vrf default ipv4 multicast topology` lists
10.8.0.0/24 via 10.13.0.1 and 10.9.0.0/24 via 10.12.0.1 in the multicast
table (Table Id 0xe0100000, SAFI Multicast). `show static topology`
lists only the unicast route.

The result stayed the same after each of these:

- flapping each of xr's interfaces and frr's
- removing the unicast address family, which left the unicast RIB with
  no static route at all, and then adding it back after the multicast
  one
- removing the multicast address family and adding it back with its
  routes in the other order

`show route ipv4 multicast` is empty on this image. Its multicast RIB
holds no route at all, not even a connected one. That held with
`multicast-routing` enabled on an interface and for a static route
whose next hop was an interface, and on IOS XRv 9000 6.0.1 too. The lab
does not configure multicast routing. What it compares is the unicast
RIB, and there the result is the same either way.

Batfish (batfish/batfish#11008) puts all three routes in the unicast
RIB: it adds 10.8.0.0/24 via 10.13.0.1 and 10.9.0.0/24 via 10.12.0.1 to
what the device has. xr's `test_main_rib_routes` is sickbayed for it.

`checks.yaml` checks xr's interfaces and its unicast RIB (10.8.0.0/24 via
10.12.0.1 only, and no 10.9.0.0/24). It also checks the multicast table
of xr's static routes and frr's connected routes. It collects xr's static
tables and `show route ipv4 multicast`.
