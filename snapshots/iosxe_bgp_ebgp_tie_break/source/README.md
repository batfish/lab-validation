# iosxe_bgp_ebgp_tie_break

One Cisco CSR1000v router (containerlab `cisco_csr1000v`, IOS-XE 17.03.08a)
and two FRR routers. The lab records how IOS-XE breaks a tie between two
eBGP paths for the same prefix that are equal on every attribute, when the
router runs `bgp bestpath compare-routerid`. It was built for
batfish/batfish#6069.

```text
   e1 (AS 65002)                e2 (AS 65003)
   router ID 10.255.0.12        router ID 10.255.0.3
          \                       /
       Gi2 \ 10.0.1.0/30         / Gi3 10.0.2.0/30
            r1 (AS 65001, router ID 10.255.0.1)
```

| Link             | Subnet      | Use  |
| ---------------- | ----------- | ---- |
| r1 Gi2 - e1 eth1 | 10.0.1.0/30 | eBGP |
| r1 Gi3 - e2 eth1 | 10.0.2.0/30 | eBGP |

e1 and e2 both originate 203.0.113.0/24 (blackhole static route and
`network`). r1 receives two paths that tie on weight, local preference,
AS-path length (one AS each), origin (IGP) and MED (0; the neighbor ASes
differ, so IOS does not compare MEDs anyway). Both are eBGP and both next
hops are on connected subnets, so the IGP metric ties too.

The two remaining tie-breakers point in opposite directions:

| Path | Neighbor address | Router ID          |
| ---- | ---------------- | ------------------ |
| e1   | 10.0.1.2 (lower) | 10.255.0.12        |
| e2   | 10.0.2.2         | 10.255.0.3 (lower) |

## Why `bgp bestpath compare-routerid`

By default IOS prefers the older of two eBGP paths before it compares router
IDs, so with the default configuration r1's choice depends on which session
came up first: the result is not repeatable, and nothing can be held to it.
`bgp bestpath compare-routerid` makes IOS skip the path-age step and select
the path from the peer with the lower router ID.

## What the device does

r1 selects e2's path, next hop 10.0.2.2, marked `best` in
`show/r1/show_ip_bgp_all.txt` and installed in `show/r1/show_ip_route.txt`.
It does so whichever path is older: the result was the same over two
deploys from scratch, flapping either session, bringing the two sessions up
in either order, and a soft and a hard clear of all sessions.

## Checks

`checks.yaml` waits for both eBGP sessions and for 203.0.113.0/24 in r1's
RIB. No check names the path r1 selects: that is what the lab records.
Right after boot the CSR marks both next hops inaccessible for about a
minute, so the route check may fail at first and pass once it settles.

## Startup configs

`configs/r1.cfg` is IOS CLI. vrnetlab prepends a bootstrap config that
creates the `admin` user and puts GigabitEthernet1 in the `clab-mgmt` VRF.
`configs/e1.conf` and `configs/e2.conf` are FRR configs.

## What Batfish does

Batfish selects e1's path, next hop 10.0.1.2 (batfish/batfish#6069). Its
best-path comparison checks whether the two AS paths are
multipath-equivalent before it reaches the router-ID step, and does so even
when only one path may be installed. The AS paths `65002` and `65003`
differ, so each path compares as worse than the other, Batfish keeps the
path it merged first, and it never compares router IDs (see also
batfish/batfish#10536). r1's `test_bgp_rib_routes` and
`test_main_rib_routes` are expected failures in `validation/sickbay.yaml`.
