# iosxr_bgp_vrf_redistribute_connected

Tests `redistribute connected` under a BGP VRF's `address-family ipv4
unicast` on IOS XR (batfish/batfish#8644). Batfish drops the last VRF
neighbor's address family when a line it does not recognize follows
`router bgp`, in the parser context of the issue's error.

## Topology

One IOS XRv 6.0.1 router under test and one FRR 10.7.1 peer.

| Node | AS    | Links                                            |
| ---- | ----- | ------------------------------------------------ |
| xr   | 65001 | Gi0/0/0/0 10.1.1.0/31, vrf CUST, to frr eth1     |
|      |       | Gi0/0/0/1 10.1.2.0/31, vrf CUST2, to frr eth2    |
| frr  | 65002 | eth1 10.1.1.1/31, eth2 10.1.2.1/31 (default VRF) |

xr has two VRFs. Each one has a loopback (Loopback1 192.0.2.1/32 in CUST,
Loopback2 192.0.2.2/32 in CUST2), `redistribute connected` in its BGP
address family, and one eBGP neighbor with a pass-all route-policy in and
out. In the running configuration CUST's block follows CUST's own
address family, CUST2's block follows CUST's neighbor block, and CUST2's
neighbor block is the last thing under `router bgp`. The next line is
`xml agent tty`, which the vrnetlab image configures.

frr originates 198.51.100.0/24 to both sessions.

## Results

xr redistributes each VRF's connected routes, the loopback and the link
subnet, with origin incomplete. frr learns 10.1.1.0/31 and 192.0.2.1/32
from the CUST session and 10.1.2.0/31 and 192.0.2.2/32 from the CUST2
session. Each VRF learns 198.51.100.0/24 from frr.

IOS XR prints a BGP VRF's `address-family` before its neighbors.

Batfish models CUST and its session as the device does. It does not
recognize CUST2's neighbor `address-family ipv4 unicast` or the lines
after it, starting from the `xml agent tty` that follows `router bgp`:
it keeps parsing the rest of the file in the neighbor's context
(`neighbor_block_rb_stanza vrf_block_rb_stanza`). The CUST2 neighbor has
no address family, the CUST2 session does not come up, and neither side
has the routes it carries. `test_main_rib_routes` and
`test_bgp_rib_routes` are sickbayed for this on both nodes.

The issue's exception, "do not currently handle per-neighbor
redistribution policies", is not raised for this configuration. The
context it was reported in is the one above.

`checks.yaml` checks both sessions and both loopback routes from the FRR
side, since `validate` has no IOS XR checks.
