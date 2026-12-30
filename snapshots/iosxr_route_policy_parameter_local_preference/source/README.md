# iosxr_route_policy_parameter_local_preference

Tests an IOS XR parameterized route-policy whose parameter is a number,
not a prefix-set: `SET_LP($LP)` runs `set local-preference $LP`. xrv
calls it with a different value on each of two eBGP sessions, so each
route's local preference shows that the device binds `$LP` to that
call's argument. batfish/batfish#10755 reports that Batfish binds
route-policy parameters only when they name a prefix-set, so evaluating
`set local-preference $LP` fails. (`iosxr_route_policy_parameter` covers
the prefix-set case, batfish/batfish#4228.)

## Topology

| Node  | AS    | Router ID  | Links                            |
| ----- | ----- | ---------- | -------------------------------- |
| xrv   | 65000 | 10.255.0.1 | Gi0/0/0/0 172.16.1.0/31 to frr-a |
|       |       |            | Gi0/0/0/1 172.16.2.0/31 to frr-b |
|       |       |            | Gi0/0/0/2 172.16.3.0/31 to frr-c |
| frr-a | 65001 | 10.255.0.2 | eth1 172.16.1.1/31               |
| frr-b | 65002 | 10.255.0.3 | eth1 172.16.2.1/31               |
| frr-c | 65000 | 10.255.0.4 | eth1 172.16.3.1/31               |

xrv is IOS XRv 6.0.1 (the `cisco_xrv` kind, with `QEMU_CPU: qemu64`);
the FRR nodes are FRR 10.7.1.

xrv's policies:

| Session  | Policy                          |
| -------- | ------------------------------- |
| frr-a in | `route-policy SET_LP(50) in`    |
| frr-b in | `route-policy SET_LP(200) in`   |
| frr-c    | iBGP, `PASS out`, next-hop-self |

xrv has no outbound policy toward frr-a and frr-b, so, as IOS XR does
for an eBGP neighbor with no policy, it sends them nothing. frr-c is
there so that the local preference xrv sets can be read from an FRR node
in `checks.yaml`, and it receives everything xrv selects.

| Prefix          | From         | Expected best on xrv and frr-c  |
| --------------- | ------------ | ------------------------------- |
| 10.0.0.0/8      | frr-a, frr-b | via frr-b, local preference 200 |
| 198.51.100.0/24 | frr-a        | via frr-a, local preference 50  |
| 203.0.113.0/24  | frr-b        | via frr-b, local preference 200 |

For 10.0.0.0/8 the path from frr-b wins on local preference alone.

## Results

The device does as the table says: xrv's BGP table lists frr-a's paths
with local preference 50 and frr-b's with 200, installs 10.0.0.0/8 via
frr-b, and frr-c receives the same local preferences. The result was the
same on each deployment, after clearing xrv's BGP sessions, after
bringing frr-b's session up before frr-a's, and after flapping frr-b's
link.

Batfish (batfish/batfish#10755) leaves `$LP` unbound: evaluating
`set local-preference $LP` throws an UnsupportedOperationException, so
its data plane computation fails and no RIB is computed for any node.
Every data-plane test is sickbayed for it.

`checks.yaml` checks the three sessions, and each prefix's AS path and
local preference on frr-c, since `validate` has no IOS XR checks.
