# frr_bgp_multipath_router_id

Tests BGP best-path selection between two paths that are not
multipath-equivalent, on a router with multipath on.

FRR has multipath on by default, and by default (no `bgp bestpath as-path
multipath-relax`) two paths are multipath-equivalent only if their AS paths
are identical. When the AS paths differ, FRR does not install the second
path as a multipath, but it still selects the best path with the remaining
tie-breakers, here the lowest router ID (RFC 4271, section 9.1.2.2, step f
as extended by RFC 4456).

batfish/batfish#10536: in a multipath BGP RIB, Batfish treats paths whose AS
paths are not multipath-equivalent as tied, keeps whichever path arrived
first, and never compares the router IDs.

## Topology

Four containerlab `frr` nodes (FRR 10.7.1), all in AS 64500.

| Node | Router ID   | Links                               |
| ---- | ----------- | ----------------------------------- |
| r1   | 10.255.0.1  | eth1 10.0.12.0/31 to r2 eth1 (iBGP) |
|      |             | eth2 10.0.13.0/31 to r3 eth1 (iBGP) |
|      |             | eth3 10.0.14.0/31 to r4 eth1 (iBGP) |
| r2   | 10.255.0.30 |                                     |
| r3   | 10.255.0.10 |                                     |
| r4   | 10.255.0.20 |                                     |

r1 is the router under test, with `maximum-paths ibgp 4`. It advertises
nothing (`route-map NONE out`). r2, r3 and r4 originate the prefixes below
with `network` and a blackhole static route, and prepend one AS in their
outbound route maps, so that the two paths r1 has for each prefix differ only
in AS path content and in the peer's router ID. Both paths have the same
local preference, AS-path length, origin and MED (none), are iBGP, and have
next hops on connected subnets.

| Prefix        | Path 1 (peer, router ID, AS path) | Path 2 (peer, router ID, AS path) |
| ------------- | --------------------------------- | --------------------------------- |
| 192.0.2.0/26  | r2, 10.255.0.30, `64496`          | r3, 10.255.0.10, `64497`          |
| 192.0.2.64/26 | r3, 10.255.0.10, `64496`          | r4, 10.255.0.20, `64497`          |

The router IDs are not in hostname order on purpose. On 192.0.2.0/26 the peer
with the lower router ID is the later of the two in hostname order, and on
192.0.2.64/26 it is the earlier. A model that selects by the order in which it
processes the two sessions, rather than by router ID, gets one of the two
prefixes wrong whichever order it uses.

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

FRR selects r3 for both prefixes (`show bgp vrf all ipv4 unicast json`,
`selectionReason` "Router ID"), and installs one next hop for each.

`checks.yaml` verifies the BGP sessions and the next hop r1 installs for
each prefix.

Batfish selects r2 for 192.0.2.0/26, the path from the first peer it
processes (batfish/batfish#10536); see `validation/sickbay.yaml`.
