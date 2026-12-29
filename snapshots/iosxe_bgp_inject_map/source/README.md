# iosxe_bgp_inject_map

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in eBGP with a hub, r1. The lab records what IOS-XE does with
BGP conditional route injection, the address-family command
`bgp inject-map <map> exist-map <map> [copy-attributes]` of
batfish/batfish#6301: while a route the exist-map matches (prefix and the
neighbor it was learned from, `match ip route-source`) is in r1's BGP
table, r1 adds the more specific prefixes that the inject-map's
`set ip address prefix-list` names to its BGP table, installs them in its
RIB and advertises them.

```text
  r2 --------------------- r1 --------------------- r3
  AS 65002   10.0.12.0/24  AS 65001  10.0.13.0/24   AS 65003
             Gi2                 Gi2 | Gi3                Gi3
```

r2 originates the aggregate 10.1.0.0/16 (a static route to Null0) and
sends it to r1 with MED 50 and community 65002:100. r1 has three
inject-maps:

```text
router bgp 65001
 address-family ipv4
  bgp inject-map INJECT_COPY exist-map EXIST_R2 copy-attributes  ! 10.1.1.0/24
  bgp inject-map INJECT_PLAIN exist-map EXIST_R2                 ! 10.1.2.0/24
  bgp inject-map INJECT_NEVER exist-map EXIST_R3                 ! 10.1.3.0/24
```

`EXIST_R2` matches 10.1.0.0/16 learned from 10.0.12.2 (r2); `EXIST_R3`
matches it learned from 10.0.13.3 (r3), which never sends it.

What IOS-XE does, on r1 and as r3 receives it:

| Prefix      | r1 BGP table                                                                         | r3 BGP table          |
| ----------- | ------------------------------------------------------------------------------------ | --------------------- |
| 10.1.0.0/16 | from r2: AS path 65002, origin IGP, MED 50, community 65002:100                      | AS path 65001 65002 i |
| 10.1.1.0/24 | injected, aggregate's attributes copied: 65002, IGP, MED 50, community               | AS path 65001 65002 i |
| 10.1.2.0/24 | injected without copy: empty (local) AS path, origin incomplete, no MED or community | AS path 65001 ?       |
| 10.1.3.0/24 | absent                                                                               | absent                |

In both cases the injected route's next hop is the aggregate's,
10.0.12.2, and it is installed in r1's RIB as an eBGP route
(`[20/50]` with copy-attributes, `[20/0]` without). `show ip bgp
10.1.1.0/24` on r1 labels the path `(injected path from 10.1.0.0/16)`.
When r2 withdraws the aggregate, r1 withdraws both injected routes.

The result is the same after every boot, after `clear ip bgp *`, after
the sessions come up in either order and after r2's interface flaps.
IOS-XE evaluates inject-maps on its BGP scan interval (60 seconds by
default), so the injected routes appear up to a minute after the
aggregate.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

r1 shows communities in the old decimal format: 65002:100 is
`Community: 4259971172` in `show ip bgp <prefix>`.

## Checks

`checks.yaml` requires the four BGP session ends up, the aggregate on r1
and r3, and both injected prefixes on r1 and r3. No check type tests that
a route is absent, so the absence of 10.1.3.0/24 is in the collected
`show ip route` and `show ip bgp` of r1 and r3 only.
