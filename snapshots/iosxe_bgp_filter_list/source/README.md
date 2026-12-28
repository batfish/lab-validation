# iosxe_bgp_filter_list

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP with a hub, r1. The lab records what IOS-XE does
with the BGP neighbor command `filter-list <as-path-acl> in|out`, the
construct of batfish/batfish#8966: alone, combined with a route-map on
the same neighbor and direction, and combined with a prefix-list.

```text
        10.0.13.0/24  Gi3            10.0.12.0/24  Gi2
  r3 ------------------------ r1 ------------------------ r2
  AS 65003                    AS 65001                    AS 65002
                               | Gi4  10.0.14.0/24
                               r4  AS 65004
```

r1's policies, one session each:

```text
ip as-path access-list 5 permit ^$
ip as-path access-list 10 permit ^65003$
ip as-path access-list 20 permit ^65004$
router bgp 65001
 address-family ipv4
  neighbor 10.0.12.2 filter-list 5 out        ! toward r2
  neighbor 10.0.12.2 route-map TO_R2 out
  neighbor 10.0.13.3 filter-list 10 in        ! from r3
  neighbor 10.0.13.3 route-map FROM_R3 in
  neighbor 10.0.14.4 filter-list 20 in        ! from r4
  neighbor 10.0.14.4 prefix-list FROM_R4 in
```

Each prefix is acted on by at most one denying policy, so each result has
one explanation.

## Outbound, r1 to r2: filter-list 5 (`^$`) and route-map TO_R2

| Prefix          | Origin, AS path at r1 | Policy                            | r2 has it?              |
| --------------- | --------------------- | --------------------------------- | ----------------------- |
| 192.168.1.0/24  | r1, empty             | both permit; TO_R2 sets metric 50 | yes, metric 50          |
| 192.168.11.0/24 | r1, empty             | TO_R2 denies                      | no                      |
| 192.168.3.0/24  | r3, `65003`           | filter-list 5 denies              | no                      |
| 192.168.12.0/24 | r1, empty             | TO_R2 prepends 65001              | yes, path `65001 65001` |

## Inbound, r3 to r1: filter-list 10 (`^65003$`) and route-map FROM_R3

| Prefix          | AS path as sent by r3             | Policy                                         | r1 has it?                    |
| --------------- | --------------------------------- | ---------------------------------------------- | ----------------------------- |
| 192.168.3.0/24  | `65003`                           | both permit; FROM_R3 sets local-preference 200 | yes, local-pref 200           |
| 192.168.34.0/24 | `65003`                           | FROM_R3 denies                                 | no                            |
| 192.168.33.0/24 | `65003 65003 65003` (r3 prepends) | filter-list 10 denies                          | no                            |
| 192.168.35.0/24 | `65003`                           | FROM_R3 prepends 65003 65003                   | yes, path `65003 65003 65003` |

## Order of evaluation

192.168.12.0/24 and 192.168.35.0/24 tell which AS path the filter-list
sees. On both, the as-path list permits the path before the route-map's
prepend and denies the path after it. The device keeps both routes, with
the prepended path, so **in both directions IOS-XE applies the
filter-list to the AS path before the route-map changes it**. The
route-map's `set` actions still apply to the routes it permits (metric 50
on 192.168.1.0/24 at r2, local-preference 200 on 192.168.3.0/24 at r1).

## Inbound, r4 to r1: filter-list 20 (`^65004$`) and prefix-list FROM_R4

| Prefix          | AS path as sent by r4             | Policy                     | r1 has it? |
| --------------- | --------------------------------- | -------------------------- | ---------- |
| 192.168.4.0/24  | `65004`                           | both permit                | yes        |
| 192.168.44.0/24 | `65004`                           | prefix-list FROM_R4 denies | no         |
| 192.168.45.0/24 | `65004 65004 65004` (r4 prepends) | filter-list 20 denies      | no         |

IOS-XE refuses a `distribute-list` on a neighbor and direction that
already has a `prefix-list`: `neighbor 10.0.14.4 distribute-list 30 in`
on r1 prints `Prefix/distribute list can not co-exist` and is not added.
So the lab has no distribute-list.

r1 applies no policy toward r3 or r4, and r2, r3 and r4 apply no inbound
policy.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`. IOS-XE stores
`network 192.168.1.0 mask 255.255.255.0` as `network 192.168.1.0` (the
mask is the classful default) and lists each neighbor's `route-map` or
`prefix-list` line before its `filter-list` line.

## Checks

`checks.yaml` requires all six BGP sessions up and the routes each policy
must let through, including 192.168.12.0/24 on r2 and 192.168.35.0/24 on
r1. No check type tests that a route is absent, so the routes the
policies drop are in the collected output only.

## Batfish

Batfish parses `neighbor ... filter-list` on IOS but does not apply it
(batfish/batfish#8966). It applies the route-maps and the prefix-list,
so it predicts r1 also learns 192.168.33.0/24 and 192.168.45.0/24 and
r2 also learns every route r1 has from r3 and r4.
`validation/sickbay.yaml` records the failures this causes.
