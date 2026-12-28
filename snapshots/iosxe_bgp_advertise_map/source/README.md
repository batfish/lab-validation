# iosxe_bgp_advertise_map

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in eBGP with a hub, r1. The lab records what IOS-XE does with
BGP conditional advertisement, the neighbor command
`advertise-map <map> exist-map <map>` of batfish/batfish#1836: r1 sends
the routes the advertise-map matches only while a route the exist-map
matches is in its BGP table.

```text
  r2 --------------------- r1 --------------------- r3
  AS 65002   10.0.12.0/24  AS 65001  10.0.13.0/24   AS 65003
             Gi2                 Gi2 | Gi3                Gi3
```

r1 originates three prefixes from loopbacks with `network` statements,
and applies the same advertise-map to both neighbors, each with its own
exist-map:

```text
route-map ADV permit 10            ! 192.168.1.0/24
route-map EXIST_PRESENT permit 10  ! 10.255.1.0/24, in r1's BGP table
route-map EXIST_ABSENT permit 10   ! 10.255.2.0/24, in no table
router bgp 65001
 address-family ipv4
  neighbor 10.0.12.2 advertise-map ADV exist-map EXIST_PRESENT
  neighbor 10.0.13.3 advertise-map ADV exist-map EXIST_ABSENT
```

| Prefix         | Role                          | r2 has it? | r3 has it? |
| -------------- | ----------------------------- | ---------- | ---------- |
| 192.168.1.0/24 | matched by ADV                | yes        | no         |
| 192.168.9.0/24 | not matched by ADV; a control | yes        | yes        |
| 10.255.1.0/24  | condition of EXIST_PRESENT    | yes        | yes        |

The condition prefixes are fixed (a loopback route on r1, and a prefix
no router has), so the result does not depend on timing: it is the same
after every boot, after `clear ip bgp *`, and after the sessions come up
in either order. IOS-XE checks the condition on its BGP scan interval
(60 seconds by default), so a route can take up to a minute to be sent
or withdrawn after its condition changes.

Routes outside the advertise-map are sent as usual, and the condition
prefix itself is sent to both neighbors: the exist-map only reads r1's
BGP table, it does not filter.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires the four BGP session ends up, the control prefix
and the condition prefix on r2 and r3, and 192.168.1.0/24 on r2. No
check type tests that a route is absent, so the absence of
192.168.1.0/24 on r3 is in the collected `show ip route` and
`show ip bgp` of r3 only.
