# frr_bgp_as_path_underscore

Tests what FRR does with `_` in a `bgp as-path access-list` regex. In FRR,
`_` matches a delimiter: the start or end of the AS path, a space, a comma,
a brace or a parenthesis. It does not match a digit, and it does not match
a literal underscore (an AS path has none).

## Topology

Two containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                              |
| ---- | ----- | ---------------------------------- |
| r1   | 65001 | eth1 10.0.0.1/31 to r2 eth1 (eBGP) |
| r2   | 65002 | eth1 10.0.0.0/31                   |

r1 is the router under test. Its inbound route map from r2 is:

```
bgp as-path access-list SEVEN seq 5 permit _7_
bgp as-path access-list UNDERSCORE seq 5 permit _65002_
!
route-map RM permit 10
 match as-path SEVEN
 set local-preference 200
!
route-map RM permit 20
 match as-path UNDERSCORE
```

r2 originates three prefixes and prepends to two of them in its outbound
route map:

| Prefix         | AS path at r1 | RM entry that matches                   |
| -------------- | ------------- | --------------------------------------- |
| 192.0.2.0/26   | 65002 7       | 10 (`_7_`), local pref 200              |
| 192.0.2.64/26  | 65002 77      | 20 (`_65002_`); `_7_` does not match 77 |
| 192.0.2.128/26 | 65002         | 20 (`_65002_`)                          |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

What r1 has (`show bgp vrf all ipv4 unicast json` on r1):

| Prefix         | FRR                 | Batfish |
| -------------- | ------------------- | ------- |
| 192.0.2.0/26   | yes, local pref 200 | no      |
| 192.0.2.64/26  | yes, local pref 100 | no      |
| 192.0.2.128/26 | yes, local pref 100 | no      |

FRR gave the same result on each fresh deploy and after clearing,
soft-clearing, shutting and re-enabling the session from either side and
flapping the link.

Batfish 2026.12 (a main-branch build) matches `_` as a literal underscore,
so neither list matches and RM denies all three prefixes
(batfish/batfish#10722). r1's BGP and main RIB tests are sickbayed for it.
`checks.yaml` verifies that r1 has all three prefixes.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_bgp_as_path_underscore --collected-dir collected --snapshots-dir snapshots
```
