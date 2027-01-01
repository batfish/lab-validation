# iosxe_bgp_aggregate_as_set

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP. The lab records what IOS-XE does with
`aggregate-address <prefix> <mask> as-set summary-only`, the command of
batfish/batfish#10941: the aggregate's AS path is an AS_SET of the ASes
of its contributors, and a neighbor whose own AS is in that set drops the
aggregate as a loop.

```text
  r3 Gi2 ---- 10.0.13.0/24 ---- Gi2
  AS 65003                          r1 Gi4 ---- 10.0.10.0/24 ---- Gi2 r0
  r4 Gi2 ---- 10.0.14.0/24 ---- Gi3 AS 64512                         AS 65000
  AS 65004
```

| Router | AS    | Originates         |
| ------ | ----- | ------------------ |
| r3     | 65003 | 198.51.100.0/25    |
| r4     | 65004 | 198.51.100.128/25  |
| r0     | 65000 | 192.0.2.0/24       |
| r1     | 64512 | the aggregate only |

r1 has

```text
router bgp 64512
 address-family ipv4
  aggregate-address 198.51.100.0 255.255.255.0 as-set summary-only
```

What the devices do:

| Router | 198.51.100.0/24                                    |
| ------ | -------------------------------------------------- |
| r1     | aggregate, AS path `{65003,65004}`, origin IGP     |
| r0     | received, AS path `64512 {65003,65004}`            |
| r3     | sent by r1 and dropped: AS 65003 is in the AS path |
| r4     | sent by r1 and dropped: AS 65004 is in the AS path |

summary-only suppresses the two /25s (`s>` in r1's `show ip bgp all`), so
r0 does not receive them. r0's 192.0.2.0/24 reaches r3 and r4 through r1.

While one contributor is missing, the AS_SET holds only the other's AS
(for instance `{65003}` with r4's session down), and the router whose
contributor is missing installs the aggregate. The collected state has
both contributors.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires every BGP session up, both contributors on r1,
the AS path of the aggregate on r1 and on r0, r0's prefix on r3 and r4
(so that r1 has sent them its routes), and the aggregate absent on r3
and r4. That the /25s are absent on r0 is not checked: IOS-XE answers
`show ip route 198.51.100.0 255.255.255.128` there with the covering
/24, so `route_absent` cannot tell. The collected `show ip route` and
`show ip bgp all` of r0 record it.
