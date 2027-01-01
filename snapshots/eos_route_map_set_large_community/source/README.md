# eos_route_map_set_large_community

Arista cEOS lab for `set large-community` in a route-map, applied
outbound to an eBGP neighbor (batfish/batfish#10943).

```
route-map RM-R3 permit 10
   match ip address prefix-list PL-LARGE
   set large-community 65001:1:1
!
router bgp 65001
   neighbor 10.0.0.1 remote-as 65003
   neighbor 10.0.0.1 route-map RM-R3 out
   neighbor 10.0.0.1 send-community
```

Built with cEOS-lab 4.37.1F on x86_64.

## Topology

```
   r1 (AS 65001)                          r3 (AS 65003)
   Lo1 10.1.0.1/32, Lo2 10.1.0.2/32       Lo0 10.3.0.3/32
   Et1 10.0.0.0/31 ---------------------- Et1 10.0.0.1/31
```

- r1 originates 10.1.0.1/32 and 10.1.0.2/32 with `network` statements,
  with no communities, and advertises them to r3 through RM-R3.
- Clause 10 of RM-R3 sets the large community 65001:1:1 on 10.1.0.1/32.
- Clause 20 sets the standard community 2:2 on 10.1.0.2/32, as a control.
- r1 uses `neighbor ... send-community` with no keyword, which on EOS
  sends standard, extended and large communities.
- r3 applies no policy.

## What the device does

| Prefix      | Clause of RM-R3                     | Communities at r3 |
| ----------- | ----------------------------------- | ----------------- |
| 10.1.0.1/32 | 10: `set large-community 65001:1:1` | large 65001:1:1   |
| 10.1.0.2/32 | 20: `set community 2:2`             | 2:2               |

`show ip bgp detail` is collected on both routers: on r1 it shows the
routes with no communities before the map, and on r3 the communities
they arrived with.

## Checks

`checks.yaml` checks the eBGP session from both ends, both routes on r3,
the control route's standard community, and the large community on
10.1.0.1/32 (`show ip bgp 10.1.0.1/32 detail` on r3).

## Tests

- `test_bgp_rib_routes` on r3 compares each route's communities.
- `validation/routing_policy_matches.json` gives Batfish's
  `testRoutePolicies` each route, with no communities, through RM-R3 and
  expects the communities r3 received.
- `validation/parse_warnings.yaml` expects Batfish to recognize the
  `set large-community` line.
