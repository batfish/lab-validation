# iosxe_bgp_maxas_limit

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP. The lab records what IOS-XE does with
`bgp maxas-limit <n>` under `router bgp`, the command of
batfish/batfish#6074: a received route whose AS path has more AS numbers
than the limit is discarded.

```text
        10.0.12.0/24
  r1 Gi2 ---------------- Gi2 r2
  AS 65001                AS 65002
                          bgp maxas-limit 2
```

r1 originates three prefixes and prepends its own AS toward r2 with the
route-map `TO_R2`, so that they reach r2 with AS paths of different
lengths. r2 has `bgp maxas-limit 2` and no other policy.

| Prefix         | AS path as r2 receives it | Length | r2 has it? |
| -------------- | ------------------------- | ------ | ---------- |
| 192.168.1.0/24 | `65001`                   | 1      | yes        |
| 192.168.2.0/24 | `65001 65001`             | 2      | yes        |
| 192.168.3.0/24 | `65001 65001 65001`       | 3      | no         |

192.168.2.0/24 shows the boundary: a path as long as the limit is kept.
r2 also originates 192.168.20.0/24, which r1 learns.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires both BGP sessions up, r2's subnet on r1, and the
two routes r2 must keep. No check type tests that a route is absent, so
the discarded 192.168.3.0/24 is in the collected `show ip bgp all` and
`show ip route` of r2 only.
