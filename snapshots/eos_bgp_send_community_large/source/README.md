# eos_bgp_send_community_large

Arista cEOS lab for `neighbor <ip> send-community standard extended large`,
the form of `send-community` that names each kind of community to send
(batfish/batfish#10932). It shows that EOS sends the neighbor the standard
community, the route target, and the large community that the route has.

Built with cEOS-lab 4.37.1F on x86_64.

## Topology

```
   r2 (AS 65002)              r1 (AS 65001)               r3 (AS 65003)
   Et1 10.0.0.1/31 ------- Et1 10.0.0.0/31
                           Et2 10.0.0.2/31 ------------ Et1 10.0.0.3/31
                           Lo1 10.1.0.1/32
```

- Two eBGP IPv4 sessions, r1-r2 on r1's Ethernet1 and r1-r3 on its
  Ethernet2. r1 has `send-community standard extended large` for both
  neighbors.
- r1 redistributes Loopback1 through the route-map `RM`, which sets
  community 1:1 and extended community `rt 65001:1`.
- Toward r3 only, r1 has the outbound route-map `RM-R3`, which sets large
  community 65001:1:1. `set large-community` changes only the large
  communities, so the route keeps 1:1 and the route target.
- r2 and r3 have no policy and keep the communities routes arrive with.

r2's route has no large community. So whether Batfish reads
`set large-community` makes no difference to r2: r2 tests only the
`send-community` line. r3 tests that the `large` keyword lets a large
community out.

## What the device does

| Router | Communities of 10.1.0.1/32                                      |
| ------ | --------------------------------------------------------------- |
| r2     | `Community: 1:1`, `Extended Community: Route-Target-AS:65001:1` |
| r3     | the same, and `Large Community: 65001:1:1`                      |

See `show ip bgp detail` on r2 and r3, and
`show bgp ipv4 unicast detail vrf all | json` (`communityList`,
`extCommunityList`, `largeCommunityList`). With no `send-community` line at
all, EOS sends neither the community nor the route target.

`show ip bgp neighbors <ip> advertised-routes detail` is collected on r1
for both neighbors.

## Checks

`checks.yaml` checks:

- the two BGP sessions, from both sides
- that r2 and r3 have 10.1.0.1/32
- the communities of each copy of the route: 1:1 and the route target on
  both, the large community on r3, and none on r2

## Tests

- `test_bgp_rib_routes` compares the standard communities, route targets
  and large communities of r2's and r3's BGP routes with Batfish's. The
  communities come from `show bgp ipv4 unicast detail vrf all | json`:
  `show ip bgp vrf all | json` prints none.
- `test_recognized_lines` checks that Batfish recognizes r1's
  `send-community standard extended large` line
  (`validation/parse_warnings.yaml`).

All three fail for batfish/batfish#10932: Batfish reports the line as
unrecognized and sends r2 and r3 no communities. They are in
`validation/sickbay.yaml`. Batfish also does not recognize
`set large-community` (batfish/batfish#10943), so r3's route would still
lack its large community once the `send-community` line is read.
