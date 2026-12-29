# iosxe_bgp_redistribute_bgp_match

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does when it redistributes static
and connected routes into BGP through a route-map whose clauses match on
BGP attributes, `match community` and `match as-path`, that a static or
connected route does not carry (batfish/batfish#6333).

```text
        10.0.12.0/24
  r1 ---------------------- r2
     Gi2                Gi2
  AS 65001              AS 65002
```

r1 has two Null0 statics and three loopbacks, and redistributes them
into BGP:

```text
ip community-list standard CL_ANY permit 65099:1
ip as-path access-list 10 permit _65099_
ip prefix-list C_DENY seq 5 permit 192.168.3.0/24
ip prefix-list C_PERMIT seq 5 permit 192.168.1.0/24
ip prefix-list C_PERMIT seq 10 permit 192.168.3.0/24
!
route-map RM_STATIC permit 10
 match community CL_ANY
!
route-map RM_CONNECTED deny 10
 match ip address prefix-list C_DENY
 match as-path 10
route-map RM_CONNECTED permit 20
 match ip address prefix-list C_PERMIT
 match as-path 10
!
router bgp 65001
 address-family ipv4
  redistribute static route-map RM_STATIC
  redistribute connected route-map RM_CONNECTED
```

No static or connected route has a community or a non-empty AS path, so
if the community-list and the as-path list were evaluated, no clause
would match and nothing would be redistributed.

| Route          | Source    | Clause it can reach                        |
| -------------- | --------- | ------------------------------------------ |
| 10.1.1.0/24    | static    | RM_STATIC 10 (permit, community only)      |
| 10.1.2.0/24    | static    | RM_STATIC 10 (permit, community only)      |
| 192.168.1.0/24 | Loopback1 | RM_CONNECTED 20 (permit, prefix + as-path) |
| 192.168.3.0/24 | Loopback3 | RM_CONNECTED 10 (deny, prefix + as-path),  |
|                |           | then 20 (permit, prefix + as-path)         |
| 192.168.2.0/24 | Loopback2 | none (control: implicit deny)              |
| 10.0.12.0/24   | Gi2       | none (control: implicit deny)              |

192.168.3.0/24 is in both C_DENY and C_PERMIT, so the deny clause decides
it: if clause 10 matches, it is not redistributed; if clause 10 does not
match, clause 20 can permit it.

r2 originates 192.168.20.0/24 so that r1's BGP table also holds a route
learned by BGP.

## What the lab shows

IOS-XE skips `match community` and `match as-path` in a route-map used
for redistribution, in permit and deny clauses alike: each clause is
decided by its other match conditions, and a clause with no other
condition matches every route.

- r1 redistributes both statics (10.1.1.0/24 and 10.1.2.0/24) through
  RM_STATIC clause 10, whose only condition is `match community`.
- r1 redistributes 192.168.1.0/24 through RM_CONNECTED clause 20, on its
  prefix-list alone.
- r1 does not redistribute 192.168.3.0/24: deny clause 10 matches it on
  its prefix-list alone. Had the deny clause's `match as-path` been false,
  the route would have reached permit clause 20, whose prefix-list also
  covers it, and been redistributed (as it is when clause 10 is removed).
- 192.168.2.0/24 and 10.0.12.0/24 reach no clause and are not
  redistributed.

r1's `show ip bgp all` holds 10.1.1.0/24, 10.1.2.0/24 and 192.168.1.0/24
as local routes (next hop 0.0.0.0, origin incomplete), and r2 installs
the three as BGP routes via 10.0.12.1. The result was the same after the
lab was brought up from scratch three times, after hard clears of the
session, a flap of the link, and after both redistribute commands were
removed and added again in the other order.

Two trials, not part of the collected files, showed the same:

- With `route-map RM_STATIC deny 5 / match community CL_ANY` added ahead
  of clause 10 and the session hard-cleared, r1 redistributed neither
  static: the deny clause, whose only condition is `match community`,
  matched both. With it removed, both came back.
- With RM_CONNECTED clause 10 removed and the session hard-cleared, r1
  redistributed 192.168.3.0/24 through clause 20. With clause 10 back,
  it did not.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires the link up on both routers, the eBGP session
established from both sides, r2's 192.168.20.0/24 on r1, and on r2 the
three routes r1 redistributes. The routes r1 does not redistribute have
no check.

## Batfish

batfish/batfish#6333: Batfish evaluates `match community` and
`match as-path` against the redistributed route. The route has no
community and an empty AS path, so neither matches, and Batfish
redistributes none of r1's statics or connected routes. Batfish's r1 BGP
RIB, r2 BGP RIB and r2 main RIB each lack 10.1.1.0/24, 10.1.2.0/24 and
192.168.1.0/24, and hold no route the devices do not. Batfish also
leaves out 192.168.3.0/24, but for another reason: clause 10 does not
match it, and neither does clause 20, so it reaches the implicit deny.
That route does not fail a test.
`test_bgp_rib_routes` on r1 and r2 and `test_main_rib_routes` on r2 are
expected failures in `validation/sickbay.yaml`.
