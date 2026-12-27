# iosxe_community_list_regex_space

Shows how Cisco IOS-XE matches an expanded community-list regex that
contains a literal space, the case in batfish/batfish#8719.

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a), one link, one eBGP session.

```text
          10.0.12.0/24  GigabitEthernet2
  r1 -------------------------------------- r2
  AS 65001                                  AS 65002
```

r1 advertises 10.1.1.0/24 and 10.1.2.0/24 (static routes to Null0) to
r2, both with communities `0:1 0:12`. Both routers run
`ip bgp-community new-format`.

r2's inbound route-map `FROM_R1`:

| seq | matches                            | sets                 |
| --- | ---------------------------------- | -------------------- |
| 10  | 10.1.1.0/24 and community-list 100 | local-preference 200 |
| 20  | 10.1.2.0/24 and community-list 101 | local-preference 150 |
| 30  | anything                           | (nothing)            |

```text
ip community-list 100 permit ^[0-1]:[1]+ [0-1]:[1-2]+$
ip community-list 101 permit ^[0-1]:[1]+_[0-1]:[1-2]+$
```

List 100 is the regex from the issue, with a literal space between the
two communities; list 101 is the same regex with `_`. IOS matches an
expanded community-list against the route's communities written as one
string, `0:1 0:12`, so both lists match: on the device, r2's BGP table
shows 10.1.1.0/24 with local-preference 200 and 10.1.2.0/24 with 150
(`show/r2/show_ip_bgp_all.txt`). A route that missed its list would
fall through to seq 30 and keep the default local-preference of 100.

`test_bgp_rib_routes` on r2 compares local-preference, so a model that
does not match the space regex shows 10.1.1.0/24 with local-preference
100 there.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

`checks.yaml` requires the eBGP session up on both sides and both
prefixes in r2's routing table.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_community_list_regex_space --collected-dir collected --snapshots-dir snapshots
```
