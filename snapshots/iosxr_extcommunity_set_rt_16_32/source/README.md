# iosxr_extcommunity_set_rt_16_32

Tests that IOS XR accepts an `extcommunity-set rt` whose route targets
have a 2-byte global and a 4-byte local administrator (`12345:123456`,
`1:4294967295`), and that the `prefix-set`s defined after those sets are
in force in a route-policy. batfish/batfish#8645 reported that Batfish
did not parse such a route target, which broke the next stanza and left
the prefix-set after it undefined. Batfish has parsed it since
batfish/batfish#10135, and matches the device on xrv.

## Topology

| Node  | AS    | Router ID  | Links                          |
| ----- | ----- | ---------- | ------------------------------ |
| xrv   | 65000 | 10.255.0.1 | Gi0/0/0/0 10.1.1.0/31 to frr-a |
|       |       |            | Gi0/0/0/1 10.1.2.0/31 to frr-b |
| frr-a | 65001 | 10.255.0.2 | eth1 10.1.1.1/31               |
| frr-b | 65002 | 10.255.0.3 | eth1 10.1.2.1/31               |

xrv is IOS XRv 6.0.1 (the `cisco_xrv` kind, with `QEMU_CPU: qemu64`);
frr-a and frr-b are FRR 10.7.1. All sessions are eBGP.

xrv's configuration holds the issue's `extcommunity-set rt EXAMPLE`
(`12345:123456`) and a second set, `EXAMPLE-TWO`, with `1:4294967295`
and `65000:100`. The device shows the sets before the prefix-sets in its
running configuration, so `EXAMPLE-TWO` is the stanza directly before
`prefix-set example`. Its inbound policy from frr-a, `FROM-FRR-A`,
drops what is in `prefix-set example` and sets local preference 200 on
what is in `prefix-set example-two`.

frr-a originates:

| Prefix           | In prefix-set | Expected on xrv                |
| ---------------- | ------------- | ------------------------------ |
| 100.100.100.0/24 | example       | dropped; not sent to frr-b     |
| 203.0.113.0/24   | example-two   | local preference 200           |
| 198.51.100.0/24  | neither       | accepted, local preference 100 |

## Results

xrv accepts the configuration (no failed startup configuration). Its BGP
table holds 198.51.100.0/24 and 203.0.113.0/24, the latter with local
preference 200, and not 100.100.100.0/24; frr-b receives the same two
prefixes. Batfish predicts the same BGP and main RIBs on xrv, so the
parse failure of batfish/batfish#8645 does not show here.

`test_main_rib_routes` and `test_bgp_rib_routes` on frr-b are sickbayed
for a different gap, batfish/batfish#10704: Batfish's IOS XR parser
loses the address-family block of xrv's last BGP neighbor when an
unrecognized top-level line (`xml agent tty`, which containerlab's XRv
image adds) follows `router bgp`. Without its outbound route-policy, xrv
advertises nothing to frr-b in Batfish's model.

`checks.yaml` checks the two sessions and the two prefixes that reach
frr-b from the FRR side, since `validate` has no IOS XR checks.
