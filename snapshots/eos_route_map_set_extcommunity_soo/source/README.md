# eos_route_map_set_extcommunity_soo

Arista cEOS lab for `set extcommunity ... soo ...` in a route-map: the
site-of-origin (SoO) extended community, alone or on the same line as a
route target. It shows that EOS sets every extended community the line
names, and that the route keeps them when it is advertised to an eBGP
peer (batfish/batfish#10933).

The line under test, as `r1` has it:

```
route-map RM permit 10
   match ip address prefix-list PL1
   set community 1:1
   set extcommunity rt 65000:1 soo 65000:2
!
router bgp 65001
   neighbor 10.0.0.1 send-community standard extended
   redistribute connected route-map RM
```

Built with cEOS-lab 4.37.1F on x86_64.

## Topology

```
   r1 (AS 65001)                          r2 (AS 65002)
   Et1 10.0.0.0/31  -------------------   Et1 10.0.0.1/31
   Lo1 10.1.0.1/32
   Lo2 10.1.0.2/32
```

- r1 redistributes its connected routes through `RM`. Each loopback /32
  is matched by its own clause; `RM` has no other clause, so Ethernet1's
  /31 is not redistributed.
- eBGP on Ethernet1, with standard and extended communities sent both
  ways.

## What the device does

| Prefix      | Lines in its clause of `RM`                                      | Communities on r1 and r2                                                              |
| ----------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| 10.1.0.1/32 | `set community 1:1`<br>`set extcommunity rt 65000:1 soo 65000:2` | Community `1:1`, Extended Community `Route-Target-AS:65000:1 Route-Origin-AS:65000:2` |
| 10.1.0.2/32 | `set extcommunity soo 65000:3`                                   | Extended Community `Route-Origin-AS:65000:3`                                          |

EOS accepts both lines and sets each extended community they name, the
route target and the site of origin, on the redistributed route. r2
receives them unchanged. In Batfish's notation the route target is
`2:65000:1` and the sites of origin are `3:65000:2` and `3:65000:3`.

A clause holds one `set extcommunity` line here on purpose: EOS merges
the `rt` and `soo` values of successive `set extcommunity` lines in a
clause into one line (`set extcommunity soo 65000:3` after
`set extcommunity rt 65000:1 soo 65000:2` reads back as
`set extcommunity rt 65000:1 soo 65000:2 soo 65000:3`), which is another
behavior than the one this lab is about.

`show ip bgp detail` is collected on both routers, beside
`show bgp ipv4 unicast detail vrf all | json`, which has the same
communities.

## Checks

`checks.yaml` checks the eBGP session from both sides, that r2 has both
prefixes, and the standard communities each arrives with. It cannot check
extended communities.

## Tests

- `test_bgp_rib_routes` compares the communities, extended ones
  included, of each BGP route on r1 and r2.
- `validation/parse_warnings.yaml` has `test_recognized_lines` expect
  Batfish to recognize both `set extcommunity` lines.

Both tests fail against Batfish while it does not parse `soo` in
`set extcommunity` (batfish/batfish#10933): it drops both lines, so its
10.1.0.1/32 has only community 1:1 and its 10.1.0.2/32 none, on r1 and
r2. `validation/sickbay.yaml` marks them as expected failures.
