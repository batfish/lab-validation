# iosxe_community_list_expanded_multi

Shows that Cisco IOS-XE matches the expanded community-list line
`ip community-list expanded CL1 permit 1:1 2:2`, the case in
batfish/batfish#1993, as one regular expression with a literal space,
not as separate matches of `1:1` and `2:2`.

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a), one link, one eBGP session.

```text
          10.0.12.0/24  GigabitEthernet2
  r1 -------------------------------------- r2
  AS 65001                                  AS 65002
```

r1 advertises five prefixes (static routes to Null0) to r2, each with
its own communities. Both routers run `ip bgp-community new-format`.
r2's inbound route-map `FROM_R1` sets local-preference 200 on a route
that matches `CL1` (seq 10) and permits the rest unchanged (seq 20,
default local-preference 100).

| prefix      | communities   | one regex `1:1 2:2` | conjunction `1:1` and `2:2` |
| ----------- | ------------- | ------------------- | --------------------------- |
| 10.1.1.0/24 | `1:1`         | no match            | no match                    |
| 10.1.2.0/24 | `2:2`         | no match            | no match                    |
| 10.1.3.0/24 | `1:1 2:2`     | match               | match                       |
| 10.1.4.0/24 | `1:1 1:5 2:2` | no match            | match                       |
| 10.1.5.0/24 | `11:1 2:22`   | no match            | match                       |

The two right-hand columns are the two readings of the line: one
regular expression, with a literal space, matched anywhere in the
route's communities written as one string, or a match of each
space-separated word on its own (what batfish/batfish#1993 proposes).
IOS writes that string in ascending order of the communities' 32-bit
values, whatever order `set community` gave them in: r1's
`set community 11:1 2:22` reads `set community 2:22 11:1` in its
running config, and `show ip bgp 10.1.5.0` on r2 prints
`Community: 2:22 11:1`. `1:1 2:2` is a substring of neither
`1:1 1:5 2:2` nor `2:22 11:1`, while `1:1` and `2:2` each occur in
both: 10.1.4.0/24 and 10.1.5.0/24 are the routes on which the two
readings differ. (The collected show commands do not include a route's
communities; local-preference is what records the match.)

On the device only 10.1.3.0/24 matches: r2 holds it with
local-preference 200 and the other four with the default 100. The line
is one regular expression, and the space in it is literal.

The local-preference of each prefix in r2's BGP table
(`show/r2/show_ip_bgp_all.txt`) records which reading the device uses,
and `test_bgp_rib_routes` on r2 compares it with Batfish's.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

`checks.yaml` requires the eBGP session up on both sides and all five
prefixes in r2's routing table.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_community_list_expanded_multi --collected-dir collected --snapshots-dir snapshots
```
