# iosxe_bgp_med_missing_as_worst

One Cisco CSR1000v router (containerlab `cisco_csr1000v`, IOS-XE 17.03.08a)
and three FRR routers. The lab records what IOS-XE does with `bgp bestpath
med missing-as-worst`: a path received without a MED is treated as if its
MED were 4294967295, the worst value, instead of 0. It was built for
batfish/batfish#6073.

```text
   e1 (AS 65002)          e2 (AS 65002) ---- e3 (AS 65002)
   router ID 10.255.0.3   router ID 10.255.0.2   iBGP
          \                 /
       Gi2 \               / Gi3
            r1 (AS 65001)
```

| Link              | Subnet      | Use            |
| ----------------- | ----------- | -------------- |
| r1 Gi2 - e1 eth1  | 10.0.1.0/30 | eBGP           |
| r1 Gi3 - e2 eth1  | 10.0.2.0/30 | eBGP           |
| e2 eth2 - e3 eth1 | 10.0.3.0/30 | iBGP, AS 65002 |

e1 and e2 are both in AS 65002, so r1 compares the MEDs of their paths; both
paths have AS path `65002` and origin IGP. r1 runs `bgp bestpath med
missing-as-worst` and `bgp bestpath compare-routerid`. The latter breaks a
tie between the two eBGP paths on router ID rather than path age, so that
e2 (the lower router ID) would win any prefix on which the MED does not
decide.

FRR always attaches a MED (0 unless a policy sets another) to a route it
originates itself, so e2 originates nothing. e3 originates the prefixes from
blackhole static routes and sends them to e2 over iBGP; e2 passes them to r1,
and FRR does not send a MED to an eBGP peer on a route it did not originate.
e1 originates its prefixes and sets their MEDs with an outbound route-map.

| Prefix          | From e1               | From e2 | Missing MED as 0    | As worst (4294967295) |
| --------------- | --------------------- | ------- | ------------------- | --------------------- |
| 192.0.2.0/24    | MED 100               | no MED  | e2 (0 < 100)        | e1 (100 < max)        |
| 198.51.100.0/24 | not sent              | no MED  | e2, metric 0        | e2, metric max        |
| 203.0.113.0/24  | MED 0, set explicitly | no MED  | e2 (tie, router ID) | e1 (0 < max)          |

The third prefix tells a missing MED from a MED of 0.

## What the device does

r1 shows each path from e2 with metric 4294967295 and selects e1, next hop
10.0.1.2, for 192.0.2.0/24 and 203.0.113.0/24 (`show/r1/show_ip_bgp_all.txt`).
It installs 198.51.100.0/24 via e2 with BGP metric 4294967295, and in the
main RIB with metric 4294967294 (`show/r1/show_ip_route.txt`).

The result was the same over two deploys from scratch, a hard clear of all
of r1's sessions, a soft inbound clear, bringing the two eBGP sessions up in
either order, and a reset of the e2-e3 iBGP session.

Batfish parses `bgp bestpath med missing-as-worst` but does not apply it, and
stores a missing MED as 0 (batfish/batfish#6073). It selects e2 for all three
prefixes with metric 0, so r1's `test_bgp_rib_routes` and
`test_main_rib_routes` are expected failures in `validation/sickbay.yaml`.
