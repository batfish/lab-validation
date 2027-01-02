# frr_route_map_match_prefix_list_repeated

Tests what FRR does with two `match ip address prefix-list` lines in one
route-map entry. FRR keeps one match of each kind per entry: the second
line replaces the first, and the running config then shows only the
second. The entry does not match a route that only the first prefix-list
permits (batfish/batfish#11036).

## Topology

Two containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                                |
| ---- | ----- | ------------------------------------ |
| r1   | 65001 | eth1 172.16.0.1/31 to r2 eth1 (eBGP) |
| r2   | 65002 | eth1 172.16.0.0/31                   |

r2 originates 10.0.0.0/8 and 192.168.0.0/16 (blackhole statics) and
sends both to r1. r1 is the router under test. Its inbound route map
from r2 is:

```
ip prefix-list A seq 5 permit 10.0.0.0/8
ip prefix-list B seq 5 permit 192.168.0.0/16
!
route-map RM permit 10
 match ip address prefix-list A
 match ip address prefix-list B
```

RM has no other entry, so a route that entry 10 does not match is denied.

## Batfish's input

`checks.yaml` sets `configs_from_startup: true`: Batfish is given each
node's startup config (`configs/<node>.conf`, wrapped in the Cumulus
concatenated format as `configs/<node>/<node>.cfg` in the snapshot). The
running config that FRR prints has only `match ip address prefix-list B`
in RM 10, so it would not show Batfish the line this lab is about. It is
kept as `show/<node>/vtysh_-c_'show_running-config'.txt`.

## Results

| Prefix         | FRR (r1)                  | Batfish              |
| -------------- | ------------------------- | -------------------- |
| 10.0.0.0/8     | denied, not in r1's RIBs  | permitted, installed |
| 192.168.0.0/16 | permitted, via 172.16.0.0 | permitted, installed |

FRR gave the same result on each fresh deploy and after clearing the
session (hard and soft) from either side, shutting it from one or both
sides, flapping the link from either side, and withdrawing both prefixes
on r2 and originating them again in the other order.

Batfish keeps both prefix-lists and matches a route that either permits
(batfish/batfish#11036). `validation/routing_policy_matches.json` asks
Batfish what RM does to each prefix; it and r1's BGP and main RIB tests
are sickbayed for the issue. `checks.yaml` verifies that r1 has
192.168.0.0/16 and does not have 10.0.0.0/8.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 300
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_route_map_match_prefix_list_repeated --collected-dir collected --snapshots-dir snapshots
```
