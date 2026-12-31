# iosxr_neighbor_group_send_extcommunity

Tests that an IOS XR neighbor inherits `send-extended-community-ebgp` from
the `neighbor-group` it uses, as it inherits `send-community-ebgp`.
batfish/batfish#10889 reports that Batfish gives such a neighbor
`sendExtendedCommunity: false`, so that in Batfish it sends no extended
communities to its eBGP peer.

## Topology

| Node  | AS    | Router ID  | Links                          |
| ----- | ----- | ---------- | ------------------------------ |
| xrv   | 65000 | 10.255.0.1 | Gi0/0/0/0 10.1.1.0/31 to frr-a |
|       |       |            | Gi0/0/0/1 10.1.2.0/31 to frr-b |
| frr-a | 65001 | 10.255.0.2 | eth1 10.1.1.1/31               |
| frr-b | 65001 | 10.255.0.3 | eth1 10.1.2.1/31               |

xrv is IOS XRv 6.0.1 (the `cisco_xrv` kind, with `QEMU_CPU: qemu64`);
frr-a and frr-b are FRR 10.7.1. Both sessions are eBGP.

xrv originates 192.0.2.0/24 (a static route to Null0 and a `network`
statement). Its outbound policy `TAG-OUT` adds the extended community
`RT:65000:1`. The two neighbors have the same settings, written in two
places:

| Neighbor         | Configured through     | Lines                                                                                |
| ---------------- | ---------------------- | ------------------------------------------------------------------------------------ |
| 10.1.1.1 (frr-a) | `use neighbor-group G` | in `G`: `remote-as`, `send-community-ebgp`, `send-extended-community-ebgp`, policies |
| 10.1.2.1 (frr-b) | the neighbor itself    | the same lines under the neighbor                                                    |

IOS XR sends no extended community to an eBGP peer without
`send-extended-community-ebgp`, so whether frr-a and frr-b receive
`RT:65000:1` shows whether each neighbor has the line.

The route carries no standard community, so the lab does not test the effect
of `send-community-ebgp`. `xrv` records where each neighbor takes both lines
from, below.

## Results

frr-a and frr-b both receive 192.0.2.0/24 with the extended community
`RT:65000:1`: the neighbor that uses the neighbor-group inherits
`send-extended-community-ebgp` from it
(`show/frr-a/vtysh_-c_'show_bgp_vrf_all_ipv4_unicast_detail_json'.txt`,
line 9, and the same file of frr-b). xrv's
`show bgp neighbor 10.1.1.1 configuration` marks `send-community-ebgp` and
`send-extended-community-ebgp` with `[n:G]`, inherited from the group; for
10.1.2.1 they are marked `[]`, configured on the neighbor itself.

The result was the same after each of: clearing xrv's sessions, clearing
them from the FRR side, bringing the two links up in either order, and a
soft clear outbound to 10.1.1.1.

FRR prints a path's communities only in
`show bgp vrf all ipv4 unicast detail json`; the BGP RIB comparison
compares them on FRR nodes when that file was collected. In Batfish, the
path frr-a receives has no communities, and `test_bgp_rib_routes` fails on
frr-a for batfish/batfish#10889. frr-b matches the device.

`checks.yaml` checks the four session ends and that 192.0.2.0/24 reached
both FRR nodes. Which communities it carries there is the behavior the lab
records, and is not checked.
