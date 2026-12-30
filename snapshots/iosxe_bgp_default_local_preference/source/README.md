# iosxe_bgp_default_local_preference

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does with
`bgp default local-preference <n>` under `router bgp`, the command of
batfish/batfish#8263.

```text
        10.0.12.0/24                10.0.13.0/24
  r2 Gi2 ------------ Gi2 r1 Gi3 ------------ Gi2 r3
  AS 65001                AS 65001                AS 65002
                          bgp default local-preference 200
```

r1 and r2 peer iBGP (r1 sets `next-hop-self` toward r2); r1 and r3 peer
eBGP. Each router originates one prefix from a loopback with a `network`
statement. Only r1 has `bgp default local-preference 200`; there is no
route-map anywhere.

| Prefix         | Originated by | Local preference on r1 | Local preference on r2 |
| -------------- | ------------- | ---------------------- | ---------------------- |
| 192.168.1.0/24 | r1            | 200 (local)            | 200 (iBGP from r1)     |
| 192.168.2.0/24 | r2            | 100 (iBGP from r2)     | 100 (local)            |
| 192.168.3.0/24 | r3            | 200 (eBGP from r3)     | 200 (iBGP from r1)     |

What the device does:

- r1 gives the default local preference, 200, to the route it originates
  and to the route it learns over eBGP, and advertises both to its iBGP
  peer r2 with LOCAL_PREF 200. r2's `show ip bgp all` shows 200 for
  192.168.1.0/24 and 192.168.3.0/24.
- The route r1 learns over iBGP keeps the LOCAL_PREF its sender set:
  192.168.2.0/24 is 100 on r1.
- In r1's own `show ip bgp all`, the LocPrf column is blank for
  192.168.1.0/24 and 192.168.3.0/24. IOS leaves it blank when a path takes
  the default value, whatever that default is. `show ip bgp 192.168.3.0`
  on r1 prints `localpref 200` for the same path. That detailed output is
  not among the collected files.
- r3 is eBGP to r1, and an eBGP update does not carry LOCAL_PREF.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires all three links and all four BGP session ends up,
and each router to have the other two routers' prefixes in its routing
table. No session in the lab stays down.
