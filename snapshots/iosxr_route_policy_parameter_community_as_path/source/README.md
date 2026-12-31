# iosxr_route_policy_parameter_community_as_path

Tests IOS XR parameterized route-policies whose parameters name a
community-set, an as-path-set, or the two halves of a community.
batfish/batfish#10849 reports that Batfish binds route-policy parameters
only when they name a prefix-set (batfish/batfish#4228, lab
`iosxr_route_policy_parameter`) or a number (batfish/batfish#10755, lab
`iosxr_route_policy_parameter_local_preference`), and not these.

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

```
community-set CS
  65000:1
end-set
as-path-set AP
  ios-regex '_65099_'
end-set
route-policy SET_COMM($AS, $V)
  set community ($AS:$V)
  pass
end-policy
route-policy SET_COMM_SET($S)
  set community $S
  pass
end-policy
route-policy MATCH_AP($S)
  if as-path in $S then
    pass
  endif
end-policy
```

| Session   | Policy                                                     |
| --------- | ---------------------------------------------------------- |
| frr-a in  | `route-policy SET_COMM(65000, 7) in`                       |
| frr-b in  | `route-policy MATCH_AP(AP) in`                             |
| frr-b out | `route-policy SET_COMM_SET(CS) out`, `send-community-ebgp` |
| frr-c     | iBGP, `route-policy PASS out`, `next-hop-self`             |

frr-a originates 10.0.0.0/8. frr-b originates 198.51.100.0/24 with AS
path `65002` and 203.0.113.0/24 with AS path `65002 65099` (it prepends
65099). xrv has no outbound policy toward frr-a, so, as IOS XR does for
an eBGP neighbor with no policy, it sends frr-a nothing.

Communities are not compared by the BGP RIB tests, so the FRR nodes turn
them into something that is:

- frr-c gives local preference 200 to a route with community 65000:7,
  and 100 to any other.
- frr-b accepts from xrv only routes with community 65000:1.

| Prefix          | On xrv               | On frr-c             | On frr-b               |
| --------------- | -------------------- | -------------------- | ---------------------- |
| 10.0.0.0/8      | from frr-a, 65000:7  | local preference 200 | community 65000:1 only |
| 198.51.100.0/24 | dropped by MATCH_AP  | absent               | (its own)              |
| 203.0.113.0/24  | from frr-b, no comm. | local preference 100 | (its own)              |

`set community $S` replaces the route's communities, so frr-b receives
10.0.0.0/8 with 65000:1 and without 65000:7.

## Results

The device does as the table says. xrv's `show bgp 10.0.0.0/8` prints
`Community: 65000:7`; frr-c holds 10.0.0.0/8 with local preference 200
and 203.0.113.0/24 with 100; xrv does not hold 198.51.100.0/24; frr-b
receives 10.0.0.0/8 with community 65000:1 only. The result was the same
on each deployment, after clearing xrv's BGP sessions, after bringing
the sessions up in the order frr-c, frr-b, frr-a, and after flapping
xrv's interface to frr-b.

`checks.yaml` checks the six session ends, each policy's result where it
lands, and that 198.51.100.0/24 is absent on xrv. It also collects each
prefix's BGP detail on xrv, frr-b and frr-c, since the BGP tables the
profiles collect do not print communities.

Batfish (batfish/batfish#10849) warns that each of the three policies
"uses parameters other than as prefix-sets or numbers", and does not
bind them. `$AS` and `$V` in `set community ($AS:$V)` stay unbound, and
evaluating them throws UnsupportedOperationException while xrv imports
frr-a's route, so its data plane computation fails and no RIB is
computed for any node. Every data-plane test is sickbayed for it. Asked
with `testRoutePolicies`, Batfish also permits SET_COMM_SET(CS) with no
community, so frr-b would reject 10.0.0.0/8, and MATCH_AP(AP) denies
every route, so 203.0.113.0/24 would be missing on xrv and frr-c. The
BGP and main RIB tests on those nodes show these once the crash is fixed.
