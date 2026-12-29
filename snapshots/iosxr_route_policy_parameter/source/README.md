# iosxr_route_policy_parameter

Tests an IOS XR parameterized route-policy, `MY_POLICY($PFX)`, whose
`if destination in $PFX then pass` takes the prefix-set it is called
with. The policy is applied with a different prefix-set on each of xrv's
two eBGP sessions, so each session shows that the device binds `$PFX` to
that call's argument. batfish/batfish#4228 reports that Batfish does not
support such policies.

## Topology

| Node  | AS    | Router ID  | Links                            |
| ----- | ----- | ---------- | -------------------------------- |
| xrv   | 65000 | 10.255.0.1 | Gi0/0/0/0 172.16.1.0/31 to frr-a |
|       |       |            | Gi0/0/0/1 172.16.2.0/31 to frr-b |
| frr-a | 65001 | 10.255.0.2 | eth1 172.16.1.1/31               |
| frr-b | 65002 | 10.255.0.3 | eth1 172.16.2.1/31               |

xrv is IOS XRv 6.0.1 (the `cisco_xrv` kind, with `QEMU_CPU: qemu64`);
frr-a and frr-b are FRR 10.7.1.

xrv's policies:

| Session   | Policy                                   | Prefix-set                      |
| --------- | ---------------------------------------- | ------------------------------- |
| frr-a in  | `route-policy MY_POLICY(FROM_A_PS) in`   | `10.0.0.0/8`, `198.51.100.0/24` |
| frr-b out | `route-policy MY_POLICY(EXAMPLE_PS) out` | `10.0.0.0/8 eq 8`               |

The other direction of each session uses `PASS`. A route the policy does
not pass is dropped, as RPL drops a route that reaches the end of a
policy without `pass`.

frr-a originates:

| Prefix          | In FROM_A_PS | In EXAMPLE_PS | Expected on xrv | Expected on frr-b |
| --------------- | ------------ | ------------- | --------------- | ----------------- |
| 10.0.0.0/8      | yes          | yes           | yes             | yes               |
| 198.51.100.0/24 | yes          | no            | yes             | no                |
| 203.0.113.0/24  | no           | no            | no              | no                |

## Results

The device does as the table says: xrv's BGP table holds 10.0.0.0/8 and
198.51.100.0/24 from frr-a, and frr-b receives only 10.0.0.0/8. The
result was the same after clearing the BGP sessions, bringing frr-b's
session up before frr-a's, and flapping xrv's interface to frr-b.

Batfish (batfish/batfish#4228) does not take the policy's arguments: it
warns that `route-policy MY_POLICY(...)` on a neighbor is not supported,
reports `$PFX` as an undefined prefix-set and `FROM_A_PS` and
`EXAMPLE_PS` as unused, and evaluates `destination in $PFX` as false.
It predicts that xrv accepts no route from frr-a and that frr-b receives
none. The BGP and main RIB tests on xrv and frr-b are sickbayed for it.

`checks.yaml` checks the two sessions and 10.0.0.0/8 on frr-b from the
FRR side, since `validate` has no IOS XR checks and no check for a
route's absence.
