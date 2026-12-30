# iosxr_route_policy_apply_order

Tests IOS XR route-policies that `apply` a route-policy whose name sorts
after their own. batfish/batfish#10752 reports that Batfish drops such an
`apply`: `A_CALLER` (`apply Z_PASS`) then reaches its end without `pass`
and drops the route, and `B_CONDITION` (`if apply Z_PASS then pass`)
evaluates its condition as false. The device passes the route through
both.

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

| Policy        | Body                              | Used on   |
| ------------- | --------------------------------- | --------- |
| `A_CALLER`    | `apply Z_PASS`                    | frr-a in  |
| `B_CONDITION` | `if apply Z_PASS then pass endif` | frr-b in  |
| `Z_PASS`      | `pass`                            | frr-a out |
| `Z_WRAP`      | `apply Z_PASS`                    | frr-b out |

`Z_WRAP` is a control: it applies the same policy as `A_CALLER`, but its
name sorts after `Z_PASS`.

frr-a originates 10.0.0.0/8 and 198.51.100.0/24; frr-b originates
10.0.0.0/8 and 203.0.113.0/24. xrv has `bgp bestpath compare-routerid`,
so its best path for 10.0.0.0/8 is frr-a's (lower router ID) whichever
session comes up first.

## Results

xrv's BGP table holds all four paths: 10.0.0.0/8 and 198.51.100.0/24
from frr-a, accepted by `A_CALLER`, and 10.0.0.0/8 and 203.0.113.0/24
from frr-b, accepted by `B_CONDITION`. frr-a receives 203.0.113.0/24
from xrv (`Z_PASS`), and frr-b receives 10.0.0.0/8 and 198.51.100.0/24
(`Z_WRAP`). The result was the same on each deploy, after a hard clear
of xrv's BGP sessions, after bringing frr-b's session up before frr-a's,
and after flapping xrv's interface to frr-a.

The running configuration xrv prints lists `Z_PASS` and `Z_WRAP` before
`A_CALLER` and `B_CONDITION`, not in the order they were configured.

`checks.yaml` checks the two sessions from the FRR side, and that each
FRR node receives the prefix only the other originates, since `validate`
has no IOS XR checks.
